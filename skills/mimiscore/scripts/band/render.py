"""Portable, deterministic rehearsal voices. No bundled soundfonts."""
import math, collections
import numpy as np
import soundfile as sf
import mido
from scipy import signal
from .model import Clock, playback_ticks, require, validate
from .playback_check import (verify_midi,check_pcm,inspect_part,audio_plan,
                             check_signal_args,check_signal_wave,playback_warnings)
SR=44100
def playevents(e):
    if not e.get('sweep'): yield e;return
    for i,(at,p,d,v) in enumerate(e['sweep']):
        yield dict(e,t=e['t']+at,n=p,d=d,v=v,id=e['id']+'.'+str(i),gate=1.0)

def arc(e):
    if not e.get('targets') or len(e['targets'])<2:
        return e.get('bend') or [[0,0],[1,0]]
    # Multi-target legacy curves are already relative to the first pitch.
    if e.get('bend') and e.get('curveIncludesTargets'):return e['bend']
    result=[[0,0]]
    for at,n in e['targets'][1:]:
        f=at/e['d'];result.extend([[max(result[-1][0],f-min(.07,f/3)),result[-1][1]],[f,n-e['n']]])
    return result+[[1,result[-1][1]]]

def sound(e,kind,clock,plain=False,*,planned=None):
    if planned is not None:check_signal_args(e,kind,planned)
    start=e['t']; nominal=clock.sec(start+e['d'])-clock.sec(start)
    v=e['v'];n=e['n'];dur=clock.sec(start+playback_ticks(e,kind,plain))-clock.sec(start)
    noise=kind=='drums' or e.get('dead')
    if noise:
        drum=37 if e.get('dead') else n
        metal=drum in (42,44,46,49,51,52,53,55,57,59)
        tail={36:.28,38:.23,41:.36,42:.11,44:.12,46:.35,49:.8,51:.48,52:.65,53:.35,55:.4,57:1.10,59:.52}.get(drum,.24)
        t=np.arange(int(tail*SR))/SR
        rng=np.random.default_rng(start*137+n)
        air=rng.standard_normal(len(t))
        air=signal.sosfilt(signal.butter(2,5500 if metal else 1200,fs=SR,btype='highpass',output='sos'),air)
        if metal:w=(.43 if drum in (49,57) else .32)*air
        else:
            f={36:51,38:182,41:82,43:97,45:128,47:141,48:152,50:173}.get(drum,141)
            w=np.sin(2*np.pi*(f*t+1.18*(1-np.exp(-t*64))))*.89
            w+=air*(.41 if drum in (38,37,40) else .095)
            if e.get('dead'):w=air*.36
        return w*np.exp(-6*t/tail)*(v/112)**1.45
    attack=e.get('attack',{'voice':.034,'guitar':.002,'keys':.006,'bass':.004}[kind])
    release=min(.047,nominal*.19) if kind=='voice' else .083 if kind=='keys' else .034
    t=np.arange(max(2,round(SR*(dur+release))))/SR
    coords=arc(e)
    # Curves are written in score ticks. Interpolate *through* tempo changes
    # and hold the last played pitch during the short audio release.
    position=t/nominal
    if e.get('bend') or e.get('expression') or len(e.get('targets',[]))>1:
        bars=slice(clock.idx(start),clock.idx(start+e['d']-1)+2)
        ticks=np.interp(t+clock.sec(start),clock.s[bars],clock.t[bars])-start
        position=np.minimum(ticks,playback_ticks(e,kind,plain))/e['d']
    semi=np.interp(position,*zip(*coords))
    # Phase integration needs one frequency per sample, including constant pitches.
    if plain and kind=='voice' and len(e.get('targets',[]))<=1:semi.fill(0)
    if kind=='voice' and not plain:semi+=.055*np.sin(2*np.pi*5.4*t)*np.clip((t-.13)*5,0,1)
    freq=440*2**((n-69+semi)/12)
    ph=2*np.pi*np.cumsum(freq)/SR
    coefs={'bass':(1,.55,.27,.13,.04),'voice':(1,.52,.21,.1,.08,.034),
        'guitar':(.84,.38,.34,.2,.1,.09,.065,.03),'keys':(1,.37,.19,.14,.05,.06)}[kind]
    y=np.zeros_like(t)
    for i,a in enumerate(coefs,1):
        if np.max(freq)*i<SR*.47:y+=a*np.sin(ph*i)*np.exp(-t*(i-1)*(.12 if kind=='voice' else .66))
    if kind=='guitar' and e.get('drive'):y=np.tanh(y*1.55)
    gain={'voice':.76,'bass':.66,'keys':.44,'guitar':.49}[kind]
    duration_decay={'voice':.075,'bass':.55,'keys':1.32,'guitar':.42}[kind]
    if e.get('palmMute'):duration_decay=11
    env=np.minimum(1,t/max(.0004,attack))*np.exp(-t*duration_decay)
    env*=np.clip((dur+release-t)/release,0,1)**2
    if 'expression'in e and not plain:env*=np.interp(position,*zip(*e['expression']))/127
    return y*env*gain*(v/100)**1.26

def check_wave(y,ident,expected_hz):
    """Block missing oscillation before other events can mask it in a mix."""
    require(np.isfinite(y).all(),ident+' 非有限波形')
    if len(y)*expected_hz>=SR*4:
        require(float(y.max())>0 and float(y.min())<0,ident+' 有声动作缺少交流波形，检查静音或直流')

def render(doc,out,plain=False):
    validate(doc)
    out.mkdir(exist_ok=False);c=Clock(doc)
    # Pad short arrangements to a known recording length, never truncate the score tail.
    reference=doc.get('referenceSeconds') or 0
    length=round(max(c.s[-1]+1.25,reference)*SR)
    voices_checked=source_checks=dry_pitch_checks=0;checks={};positions={}
    curve_checks=collections.Counter()
    paths=[];peak=0;tracks=doc['tracks'];pans={'voice':0,'keys':.23,'bass':0,'drums':0,'guitar':-.3}
    mix=np.zeros((length,2),dtype=np.float32)
    for tr in tracks:
        x=np.zeros(length,dtype=np.float32)
        pending=iter(audio_plan(doc,tr))
        for e in doc['events']:
            if e['track']!=tr['id']:continue
            for z in playevents(e):
                plan=next(pending,None)
                require(plan is not None,z['id']+' WAV 合成多出动作')
                check_signal_args(z,tr['kind'],plan)
                idx=round(c.sec(z['t'])*SR)
                y=sound(dict(z,drive=tr['program'] in (29,30)),tr['kind'],c,plain,planned=plan)
                source_checks+=1
                dry_pitch_checks+=check_signal_wave(y,SR,plan,z,c,plain,curve_checks)
                if tr['kind']=='voice' and not z.get('dead'):
                    check_wave(y,z['id'],440*2**((z['n']-69)/12))
                    voices_checked+=1
                x[idx:idx+len(y)]+=y[:max(0,length-idx)]
        missing=next(pending,None)
        if missing:raise ValueError(missing[0]+' WAV 合成缺少动作')
        x*=tr.get('monitor',1.0)
        require(np.isfinite(x).all(),tr['id']+' 非有限监听数据')
        pan=tr.get('pan',pans[tr['kind']])
        if tr['kind']=='guitar' and 'pan' not in tr and sum(t['kind']=='guitar' for t in tracks[:tracks.index(tr)])%2:pan=-pan
        positions[tr['id']]=pan
        require(-1<=pan<=1,'pan')
        stereo=x[:,None]*np.array([math.sqrt(1-pan),math.sqrt(1+pan)],np.float32)
        peak=max(peak,float(np.abs(stereo).max()));mix+=stereo
        p=out/(tr['id']+'.wav')
        sf.write(p,stereo,SR,subtype='FLOAT');paths.append(p)
    peak=max(peak,float(np.abs(mix).max()))
    require(peak>0,'empty preview');gain=.89/peak
    mix*=gain
    sf.write(out/'mix.wav',mix,SR,subtype='PCM_24')
    check_pcm(out/'mix.wav',mix,SR)
    levels={}
    for tr,p in zip(tracks,paths):
        v,rate=sf.read(p,dtype='float32');v*=gain
        sf.write(p,v,rate,subtype='PCM_24')
        check_pcm(p,v,SR)
        checks[p.stem]=inspect_part(doc,tr,p,SR,plain)
        levels[p.stem]=float(np.max(np.abs(v)))
        if any(e['track']==p.stem for e in doc['events']):
            require(levels[p.stem]>0,p.stem+' 非空声部意外静音')
    peakError=0
    from contextlib import ExitStack
    with ExitStack() as st:
        clips=[st.enter_context(sf.SoundFile(p)) for p in paths]
        for block in sf.blocks(out/'mix.wav',blocksize=8192):
            rebuilt=sum(f.read(len(block)) for f in clips)
            peakError=max(peakError,float(np.max(abs(rebuilt-block))))
    require(peakError<2e-7*(len(paths)+1),'stem sum failed')
    return dict(gain=gain,frames=length,rate=SR,peakByPart=levels,maxError=peakError,plain=plain,
        voicesChecked=voices_checked,sourceChecks=source_checks,dryPitchChecks=dry_pitch_checks,
        referenceDeltaFrames=length-round(reference*SR) if reference else None,
        emptyParts=[k for k,v in levels.items()if v==0],windowChecks=checks,pan=positions,
        articulationChecks=dict(curve_checks),warnings=playback_warnings(doc,plain=plain))

def wheel_points(curve,duration,length):
    """MIDI holds each value. Sample at most 8 ticks apart, finer on steep ramps."""
    offsets={0,length-1}
    for f,_ in curve:
        if round(f*duration)<length:offsets.add(round(f*duration))
    for (f,a),(g,b) in zip(curve,curve[1:]):
        if a!=b:
            step=8
            while step>1 and abs(a-b)*step>(g-f)*duration/8:step//=2
            offsets.update(range(math.ceil(f*duration),min(length,math.ceil(g*duration)),step))
    times=sorted(offsets)
    f,y=zip(*curve)
    return zip(times,np.interp(np.asarray(times)/duration,f,y))

def midi(doc,p):
    """One shared port. Prefer stable channels, lending idle ones when needed."""
    validate(doc)
    mf=mido.MidiFile(type=1,ticks_per_beat=960);c=Clock(doc)
    def commit(queue):
        tr=mido.MidiTrack();mf.tracks.append(tr);t=0
        for at,priority,x in sorted(queue,key=lambda q:q[:2]):
            tr.append(x.copy(time=at-t));t=at
        tr.append(mido.MetaMessage('end_of_track',time=max(0,c.t[-1]-t)))
    q=[]
    for i,b in enumerate(c.b):
        q.extend([(c.t[i],0,mido.MetaMessage('time_signature',numerator=b['num'],denominator=b['den'])),
                  (c.t[i],0,mido.MetaMessage('set_tempo',tempo=mido.bpm2tempo(b['bpm'])))])
    commit(q)
    tracks={tr['id']:tr for tr in doc['tracks']}
    queues={k:[(0,-10,mido.MetaMessage('track_name',name=k))] for k in tracks}
    melodic=[i for i in range(16) if i!=9]
    pool=melodic.copy()
    home={};span={}
    for key,tr in tracks.items():
        home[key]=9 if tr['kind']=='drums' else (pool.pop(0) if pool else None)
        span[key]=12
    events=[]
    for parent in doc['events']:
        for e in playevents(parent):
            curve=arc(e);key=e['track']
            if tracks[key]['kind'] in ('guitar','bass','voice'):
                span[key]=max(span[key],math.ceil(max(abs(y) for _,y in curve)))
            events.append((e,curve))
    active=collections.defaultdict(list);owner={};release={}
    for e,curve in sorted(events,key=lambda z:z[0]['t']):
        t=e['t'];key=e['track'];n=e['n'];q=queues[key]
        end=t+playback_ticks(e,tracks[key]['kind'])
        moving=any(y for x,y in curve)
        if home[key]==9:
            candidates=[9]
        else:
            # Preserve ordinary assignments. A borrowed home returns only after
            # a real gap, because same-tick commands in different tracks may
            # be replayed in either order by an SMF reader.
            preferred=[home[key]] if home[key] is not None else []
            candidates=dict.fromkeys(preferred+pool+[ch for ch in melodic if owner.get(ch)==key]+melodic)
        for ch in candidates:
            live=active[ch]=[z for z in active[ch] if z[1]>t]
            if owner.get(ch,key)!=key and release.get(ch,-1)>=t:continue
            if live and (moving or any(z[3] or (z[2]==n and z[:2]!=(t,end)) for z in live)):continue
            break
        else:raise ValueError(e['id']+' MIDI 同时发音所需独立通道不足，未降级保存')
        if owner.get(ch)!=key and ch!=9:
            q.append((t,-4,mido.Message('program_change',program=tracks[key]['program'],channel=ch)))
            for ctl,val in [(101,0),(100,0),(6,span[key]),(38,0),(101,127),(100,127)]:
                q.append((t,-3,mido.Message('control_change',channel=ch,control=ctl,value=val)))
        owner[ch]=key;release[ch]=max(end,release.get(ch,0))
        active[ch].append((t,end,n,moving))
        if moving:
            for delta,y in wheel_points(curve,e['d'],end-t):
                at=t+delta
                pitch=max(-8192,min(8191,round(y*8192/span[key])))
                q.append((at,1,mido.Message('pitchwheel',pitch=pitch,channel=ch)))
            q.append((end,-5,mido.Message('pitchwheel',channel=ch,pitch=0)))
        q.append((t,2,mido.Message('note_on',note=n,velocity=e['v'],channel=ch)))
        q.append((end,-6,mido.Message('note_off',note=n,velocity=0,channel=ch)))
    for queue in queues.values():commit(queue)
    # Snapshot before handing a mutable stream to the writer. Verify semantics separately.
    events_before=[tuple(m.bytes() + [m.time] for m in track) for track in mf.tracks]
    mf.save(p)
    stats=verify_midi(doc,p)
    require(events_before==[tuple(m.bytes()+[m.time] for m in tr) for tr in mido.MidiFile(p).tracks],
            'MIDI 写盘指令与计划不一致')
    return stats
