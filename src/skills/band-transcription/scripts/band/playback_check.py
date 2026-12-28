"""Read serialized data against score actions without using the playback expander."""
from collections import Counter,defaultdict,deque
from bisect import bisect_right
import numpy as np
import mido
import soundfile as sf
from .model import require

def expected(doc,part):
    # A drawn sweep has one parent and an explicit list of played children.
    for e in doc['events']:
        if e['track']!=part:continue
        rows=e.get('sweep')
        if rows:
            for delta,n,d,v in rows:
                yield (e['t']+delta,e['t']+delta+d,n,v,e)
        else:
            yield (e['t'],e['t']+max(1,round(e['d']*e['gate'])),e['n'],e['v'],e)

def verify_midi(doc,path):
    smf=mido.MidiFile(path)
    require(smf.type==1 and smf.ticks_per_beat==960 and len(smf.tracks)==1+len(doc['tracks']),'MIDI 格式、轨数或时基')
    tick=0;tempo=[];meters=[]
    for bar in doc['bars']:
        tempo.append((tick,round(60_000_000/bar['bpm'])))
        meters.append((tick,bar['num'],bar['den']))
        tick+=bar['ticks']
    at=0;got_tempo=[];got_meters=[]
    for m in smf.tracks[0]:
        at+=m.time
        if m.type=='time_signature':got_meters.append((at,m.numerator,m.denominator))
        elif m.type=='set_tempo':got_tempo.append((at,m.tempo))
        else:require(m.type=='end_of_track','MIDI 指挥轨额外指令')
    require(at==tick and meters==got_meters and tempo==got_tempo,'MIDI 拍号、速度、末拍')
    intervals=defaultdict(list);controls=defaultdict(list);port=defaultdict(list)
    count=targets=0;parts={}
    for tr,stream in zip(doc['tracks'],smf.tracks[1:]):
        key=tr['id'];percussion=tr['kind']=='drums'
        require(stream.name==key,'MIDI 轨名 '+key)
        notes=defaultdict(deque);resolved=defaultdict(deque);program={};wheel=defaultdict(list)
        rpn=defaultdict(lambda:[127,127]);ranges={}
        at=0;names=0
        for m in stream:
            at+=m.time
            require(at<=tick,key+' MIDI 越界')
            if m.type=='track_name':names+=1;continue
            if m.type=='end_of_track':continue
            require(not m.is_meta and hasattr(m,'channel') and (m.channel==9)==percussion,key+' MIDI 端口或通道类型不符')
            ch=m.channel
            if not percussion:port[ch].append((at,key,m,tr['program'],tr['kind']))
            if m.type=='note_on' and m.velocity:
                require(percussion or (program.get(ch)==tr['program'] and ch in ranges),key+' MIDI 声部音色或音域未初始化')
                notes[ch,m.note].append((at,m.velocity))
            elif m.type in ('note_off','note_on'):
                require(notes[ch,m.note],key+' MIDI 收音无法匹配通道或音高')
                start,v=notes[ch,m.note].popleft()
                require(at>start,key+' MIDI 零时值')
                resolved[start,at,m.note,v].append(ch)
                intervals[ch].append((start,at,key,m.note))
            else:
                require(not percussion,key+' 鼓轨不应含通道控制')
                controls[ch].append((at,key))
                if m.type=='program_change':
                    require(m.program==tr['program'],key+' MIDI 音色错误')
                    program[ch]=m.program
                elif m.type=='control_change':
                    if m.control==101:rpn[ch][0]=m.value
                    elif m.control==100:rpn[ch][1]=m.value
                    elif m.control==6 and rpn[ch]==[0,0] and m.value:ranges[ch]=m.value
                    else:require(m.control==38 and m.value==0 and rpn[ch]==[0,0],key+' MIDI 未声明控制器')
                elif m.type=='pitchwheel':
                    require(ch in ranges,key+' MIDI 未定义音域')
                    wheel[ch].append((at,m.pitch*ranges[ch]/8192))
                else:raise ValueError(key+' MIDI 额外指令 '+m.type)
        require(at==tick and names==1 and not any(notes.values()),key+' MIDI 末拍、名称或未收音')
        actual=Counter({k:len(v) for k,v in resolved.items()})
        desired=list(expected(doc,key))
        require(Counter(z[:4] for z in desired)==actual,key+' MIDI 触发、力度或收音不符')
        parts[key]=len(desired);count+=len(desired)
        timeline={ch:[t for t,_ in rows] for ch,rows in wheel.items()}
        for t,stop,n,v,e in desired:
            ch=resolved[t,stop,n,v].popleft()
            if tr['kind']!='voice':continue
            anchors=e.get('targets') or [[0,n]]
            if e.get('bend') and (len(anchors)==1 or e.get('curveIncludesTargets')):
                # A sung grace/approach can begin below its written pitch.
                # Reconstruct explicit vocal control points in score ticks.
                by_tick={min(stop-t-1,round(f*e['d'])):n+delta for f,delta in e['bend']}
                anchors=list(by_tick.items())
            for rel,p in anchors:
                i=bisect_right(timeline.get(ch,[]),t+rel)-1
                delta=wheel[ch][i][1] if i>=0 else 0
                require(abs(n+delta-p)<.02,e['id']+' MIDI 目标音高偏移或超出范围')
                targets+=1
    # The same physical channel can be lent to another track between notes.
    # Replay channel state across *all* tracks, not just within each file stream.
    for ch,commands in port.items():
        owner=program=span=None;value=0;active=0;parameter=[127,127]
        for at,key,m,want,kind in sorted(commands,key=lambda item:item[0]):
            if owner!=key:
                require(not active and value==0 and m.type=='program_change',key+' MIDI 换轨未清零或未重设音色')
                owner=key;span=None;parameter=[127,127]
            if m.type=='program_change':
                require(not active,key+' MIDI 持音中更换音色')
                program=m.program
            elif m.type=='control_change':
                require(not active,key+' MIDI 持音中更换音域')
                if m.control==101:parameter[0]=m.value
                if m.control==100:parameter[1]=m.value
                if m.control==6 and parameter==[0,0]:span=m.value
            elif m.type=='pitchwheel':
                value=m.pitch
                require(kind!='keys' or value==0,key+' MIDI 键盘音高被控制器改写')
            elif m.type=='note_on' and m.velocity:
                require(program==want and span and parameter==[127,127],key+' MIDI 实际端口状态不符')
                active+=1
            else:active-=1
        require(active==0 and value==0,'MIDI 通道未复位')
    for ch,spans in intervals.items():
        active=[];last={}
        for start,end,key,n in sorted(spans):
            active=[r for r in active if r[1]>start]
            require(all(r[2]==key and (r[3]!=n or (r[0],r[1])==(start,end)) for r in active),
                    key+' MIDI 同通道被并行占用或同音收音歧义')
            active.append((start,end,key,n))
        for t,key in sorted(controls[ch]):
            # A control on another track may affect every sounding note on this port.
            last.setdefault(key,[]).append(t)
        for start,end,key,_ in spans:
            for owner,times in last.items():
                if owner==key:continue
                j=bisect_right(times,start-1)
                require(j==len(times) or times[j]>=end,key+' MIDI 其他声部改写通道状态')
    return dict(attacks=count,releases=count,clockBars=len(meters),vocalPitchChecks=targets,parts=parts,
                offset=doc['offset'],warnings=[])

def check_pcm(path,expected_pcm,rate):
    """Compare every decoded sample with the intended buffer and file format."""
    with sf.SoundFile(path) as file:
        require((file.format,file.subtype,file.channels,file.samplerate,len(file))==
                ('WAV','PCM_24',2,rate,len(expected_pcm)),path.name+' WAV 规格或长度变化')
        for start in range(0,len(file),65536):
            actual=file.read(65536,dtype='float64')
            ref=expected_pcm[start:start+len(actual)]
            require(np.max(np.abs(actual-ref))<=2**-23,path.name+' WAV 写盘数据偏离原声道或丢失样本')

def inspect_part(doc,tr,path,rate,plain=False):
    # Reconstruct absolute seconds independently from the written tempo segments.
    tick=[0];sec=[float(doc['offset'])]
    for b in doc['bars']:
        tick.append(tick[-1]+b['ticks'])
        sec.append(sec[-1]+b['ticks']/16/b['bpm'])
    def seconds(t):
        i=min(len(tick)-2,bisect_right(tick,t)-1)
        return sec[i]+(t-tick[i])/16/doc['bars'][i]['bpm']
    key=tr['id']
    entries=sorted(expected(doc,key),key=lambda x:x[0])
    voiced=checked=0
    panned=0
    with sf.SoundFile(path) as f:
        last_end=0
        for j,(t,end,n,v,e) in enumerate(entries):
            start=seconds(t)
            if plain:
                length=round(.94*(end-t if e.get('sweep') else e['d']))
                last_target=(e.get('targets') or [[0,n]])[-1][0]
                stop=seconds(t+max(1,length,last_target+1))
            else:stop=seconds(end)
            # Check short attacks independently of the mix. Overlap does not prove identity.
            f.seek(round(start*rate))
            block=f.read(max(4,round(min(.08,stop-start)*rate)))
            require(len(block) and np.max(np.abs(block))>0,e['id']+' WAV 拍位无声')
            if 'pan' in tr:
                power=np.square(block).sum(axis=0)
                if np.max(abs(block))>.001:
                    actual=(power[1]-power[0])/power.sum()
                    require(abs(actual-tr['pan'])<.002,e['id']+' WAV 左右声像偏离母稿')
                    panned+=1
            checked+=1
            if tr['kind']=='voice' and not e.get('dead'):
                anchors=e.get('targets') or [[0,n]]
                next_start=seconds(entries[j+1][0]) if j+1<len(entries) else stop
                for idx,(rel,pitch) in enumerate(anchors):
                    lo=max(seconds(t+rel)+.012,last_end)
                    hi=min(stop,next_start)
                    if idx+1<len(anchors):
                        # Sample the stable interval before any transition.
                        hi=min(hi,seconds(t+anchors[idx+1][0]-.08*e['d']))
                    length=min(.12,hi-lo)
                    freq=440*2**((pitch-69)/12)
                    if length<.06 or length*freq<8:continue
                    f.seek(round(lo*rate))
                    x=f.read(round(length*rate)).mean(1)
                    if e.get('curveIncludesTargets') or (e.get('bend') and len(anchors)==1 and not plain):continue
                    require(abs(x).max()>0,e['id']+' WAV 目标窗缺音')
                    power=abs(np.fft.rfft(x*np.hanning(len(x)),n=16384))
                    peak=power.argmax()*rate/16384
                    require(abs(peak-freq)<max(4,.018*freq),e['id']+' WAV 稳态音高不符')
                    voiced+=1
                last_end=max(last_end,stop+.05)
    return dict(activeWindows=checked,stableVoiceWindows=voiced,explicitPanWindows=panned)
