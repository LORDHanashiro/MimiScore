"""Read serialized data against score actions without using the playback expander."""
from collections import Counter,defaultdict,deque
from bisect import bisect_left,bisect_right
from copy import deepcopy
import numpy as np
import mido
import soundfile as sf
from .model import require

def playback_warnings(doc,*,plain=False,midi=False):
    kinds={tr['id']:tr['kind'] for tr in doc['tracks']}
    rows=[]
    for e in doc['events']:
        def warn(code,message):
            rows.append(dict(id=e['id'],part=e['track'],tick=e['t'],code=code,message=message))
        curve=e.get('bend') or []
        if e.get('legatoToNext'):
            warn('legato-not-rendered','击勾弦按两个音发声，不能靠本试奏判断再拨。以谱面连奏标记和原录为准。')
        if midi and e.get('dead'):
            warn('dead-pitched','MIDI 保留指板音高，实际为死音，不能作和声依据。')
        if e.get('slide') and not curve:
            warn('slide-direction','只有滑出方向。未给音高曲线，保持原音，不推测落点。')
        elif e.get('slide') and (curve[-1][1]-curve[0][1])*(1 if e['slide']=='up' else -1)<=0:
            warn('slide-curve','曲线首尾无法确认所写滑出方向。按曲线播放，请核谱。')
        if e.get('staccato') and (kinds[e['track']]=='drums' or e.get('dead') or
                                   e.get('sweep') or curve or len(e.get('targets',[]))>1):
            warn('staccato-conflict','断奏与独立动作或特殊发声并存，保留原收音。请与 GP 试奏对照。')
        if any(a!=b and g*e['d']>round(e['gate']*e['d']) for (_,a),(g,b) in zip(curve,curve[1:])):
            warn('curve-release','母稿收音早于音高变化结束，按收音位置停止，核实目标时值。')
        if midi and ('attack' in e or 'expression' in e):
            warn('wav-envelope','MIDI 保留谱面起点。慢起音或表情包络请听正常 WAV。')
        if plain and curve and kinds[e['track']]=='voice' and len(e.get('targets',[]))<2:
            warn('plain-voice','关微调略去单目标人声音高曲线，正常回听保留。')
    if midi:
        rows.extend(dict(code='pan-wav-only',part=t['id'],message='显式声像只用于 WAV，MIDI 不含声像控制，GP 不随该值变化。')
                    for t in doc['tracks'] if 'pan' in t)
    return rows

def expected(doc,part):
    # A drawn sweep has one parent and an explicit list of played children.
    kind=next(tr['kind'] for tr in doc['tracks'] if tr['id']==part)
    for e in doc['events']:
        if e['track']!=part:continue
        rows=e.get('sweep')
        if rows:
            for delta,n,d,v in rows:
                yield (e['t']+delta,e['t']+delta+d,n,v,e)
        else:
            length=max(1,round(e['d']*e['gate']))
            if (e.get('staccato') and kind!='drums' and not e.get('dead')
                    and not e.get('bend') and len(e.get('targets',[]))<=1):
                length=min(length,max(1,round(e['d']/2)))
            yield (e['t'],e['t']+length,e['n'],e['v'],e)

def articulation(e):
    return tuple(e.get(k) for k in ('bend','curveIncludesTargets','targets','attack',
                                    'expression','staccato','slide','dead','palmMute'))

def audio_plan(doc,track):
    """Snapshot child identities and synthesis inputs before the expander runs."""
    key=track['id']
    rows=[]
    child=Counter()
    for t,end,n,v,parent in expected(doc,key):
        ident=parent['id']
        if parent.get('sweep'):
            suffix=child[ident];child[ident]+=1
            ident+='.'+str(suffix)
            d=end-t;gate=1
        else:
            d=parent['d'];gate=parent['gate']
        rows.append((ident,key,track['kind'],t,d,n,v,gate,deepcopy(articulation(parent)),end))
    return rows

def check_signal_args(e,kind,planned):
    actual=(e['id'],e['track'],kind,e['t'],e['d'],e['n'],e['v'],e['gate'],articulation(e))
    require(actual==planned[:-1],planned[0]+' WAV 合成输入与母稿不符，实际动作 '+str(e['id']))

def check_signal_wave(y,rate,planned,e,clock,plain,stats):
    """Probe each dry signal, before another key or unison could mask an error."""
    ident,_,kind,t,d,n,velocity,_,_,end=planned
    require(y.ndim==1 and len(y) and np.isfinite(y).all() and np.max(abs(y))>0,
            ident+' WAV 混合前动作静音或非有限')
    if kind=='drums' or e.get('dead'):return 0
    if kind=='voice' and e.get('attack',0)>=.06 and (plain or not e.get('expression')):
        # Normalize only the first quarter of the requested rise. A missing
        # ramp, or silence substituted for it, fails even if the peak is fine.
        attack=e['attack']
        size=round(rate*min(attack/4,clock.sec(end)-clock.sec(t)))
        floor=n+min([p for _,p in e.get('bend',[])] +
                    [p-n for _,p in e.get('targets',[])] + [0])
        if size*440*2**((floor-69)/12)>=4*rate:
            ramp=np.arange(size)/rate/attack
            relative=np.linalg.norm(y[:size])/np.linalg.norm(ramp)/(.76*(velocity/100)**1.26)
            require(.28<relative<1.35,ident+' WAV 慢起音包络偏离母稿')
            stats['voiceAttack']+=1
    if e.get('staccato'):
        seconds=clock.sec(end)-clock.sec(t)
        release={'voice':min(.047,.19*(clock.sec(t+d)-clock.sec(t))),'keys':.083}.get(kind,.034)
        require(abs(len(y)-(seconds+release)*rate)<=1,ident+' WAV 断奏收音不符')
        stats['staccato']+=1
    if e.get('bend') and (len(e.get('targets',[]))<=1 or e.get('curveIncludesTargets')):
        if not (plain and kind=='voice' and len(e.get('targets',[]))<=1):
            stats['curveWindows']+=check_curve_wave(y,rate,e,clock,end)
            return 0
    if e.get('expression') or len(e.get('targets',[]))>1:return 0
    # Only a steady oscillator with enough cycles for a distinct fundamental.
    # Very short or shaped events still get argument, audibility and PCM checks.
    freq=440*2**((n-69)/12)
    length=min(len(y),round(rate*.15))
    if length<rate*.06 or length*freq<8*rate:return 0
    spectrum=np.abs(np.fft.rfft(y[:length]*np.hanning(length),n=16384))
    peak=spectrum.argmax()*rate/16384
    require(abs(peak-freq)<max(4,.018*freq),f'{ident} WAV 混合前音高 {peak:.1f} Hz，预期 {freq:.1f} Hz')
    return 1

def check_curve_wave(y,rate,e,clock,end):
    """Measure energy tracking the written fundamental, including moving ramps."""
    start=e['t']
    size=min(len(y),round(rate*(clock.sec(end)-clock.sec(start))))
    times=np.arange(size)/rate+clock.sec(start)
    positions=(np.interp(times,clock.s,clock.t)-start)/e['d']
    offsets=np.interp(positions,*zip(*e['bend']))
    cycles=np.cumsum(440*2**((e['n']-69+offsets)/12))/rate
    checked=0
    # Twelve cycles keep vocal vibrato within a fraction of a turn. Shaped
    # amplitude and drive are allowed; avoid measuring an inaudible window.
    edges=np.searchsorted(cycles,np.arange(0,cycles[-1],12)) if size else []
    for a,b in zip(edges,edges[1:]):
        chunk=y[a:b]
        rms=np.sqrt(np.mean(chunk**2))
        if rms<1e-8 or abs(chunk).max()>5*rms:continue
        coherent=abs(np.mean(chunk*np.exp(-2j*np.pi*cycles[a:b])))/rms
        require(coherent>.2,e['id']+' WAV 音高曲线偏离母稿')
        checked+=1
    return checked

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
    count=targets=curve_checks=0;parts={}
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
                initial=wheel[ch][-1][1] if wheel[ch] else 0
                notes[ch,m.note].append((at,m.velocity,initial))
            elif m.type in ('note_off','note_on'):
                require(notes[ch,m.note],key+' MIDI 收音无法匹配通道或音高')
                start,v,initial=notes[ch,m.note].popleft()
                require(at>start,key+' MIDI 零时值')
                resolved[start,at,m.note,v].append((ch,initial))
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
            ch,initial=resolved[t,stop,n,v].popleft()
            if tr['kind'] not in ('guitar','bass','voice'):continue
            # Legacy multi-target vocals use the written targets until an
            # editor explicitly declares a complete pitch contour.
            use_curve=e.get('bend') and (len(e.get('targets',[]))<=1 or e.get('curveIncludesTargets'))
            onset=e['bend'][0][1] if use_curve else 0
            require(abs(initial-onset)<.02,e['id']+' MIDI 拨弦或发声瞬间的音高不符')
            anchors=e.get('targets') or [[0,n]]
            if use_curve:
                # Rebuild expected pitch from the score even when the writer
                # omitted every wheel message. Ignore commands after key-up.
                times=timeline.get(ch,[])
                lo,hi=bisect_left(times,t),bisect_left(times,stop)
                f,y=zip(*e['bend'])
                sample={at-t for at in times[lo:hi]}|{0,stop-t-1}
                for (x,a),(z,b) in zip(e['bend'],e['bend'][1:]):
                    if a!=b:
                        sample.update(range(int(np.ceil(x*e['d'])),min(stop-t,int(np.ceil(z*e['d']))),8))
                sample.update(round(x*e['d']) for x in f if round(x*e['d'])<stop-t)
                offsets=sorted(sample)
                wanted=np.interp(np.asarray(offsets)/e['d'],f,y)
                anchors=[(at,n+delta) for at,delta in zip(offsets,wanted)]
                curve_checks+=len(anchors)
            elif tr['kind']!='voice':
                times=timeline.get(ch,[])
                anchors=[(at-t,n) for at in set([t]+times[bisect_left(times,t):bisect_left(times,stop)])]
            for rel,p in anchors:
                i=bisect_right(timeline.get(ch,[]),t+rel)-1
                delta=wheel[ch][i][1] if i>=0 else 0
                require(abs(n+delta-p)<.02,e['id']+' MIDI 目标音高偏移或超出范围')
                if tr['kind']=='voice' and not use_curve:targets+=1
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
                curveChecks=curve_checks,offset=doc['offset'],warnings=playback_warnings(doc,midi=True))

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
            if plain and not (e.get('staccato') or e.get('bend')):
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
