"""Local audio decoding, HPSS, evidence table and one-layer statistical suggestions."""
from pathlib import Path
import csv,math,subprocess,os,itertools,re
import soundfile as sf
import numpy as np
from scipy import signal,ndimage
from .model import Clock,dump,sha,read,validate,require
RATE=16000
def decode(file,out):
    import imageio_ffmpeg
    require(file.is_file() and not file.is_symlink(),'需要可读本地录音')
    # File protocol only. A remote URL belongs in the version/rights review before intake.
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),'-hide_banner','-loglevel','error','-nostdin','-n',
     '-protocol_whitelist','file','-i',str(file.resolve()),'-map','0:a:0','-ac','2','-ar','44100','-c:a','pcm_f32le',str(out)],check=True)
def waves(path,start=0,dur=None):
    sr=sf.info(path).samplerate
    x,_=sf.read(path,start=int(sr*start),frames=-1 if dur is None else int(dur*sr),always_2d=True,dtype='float32')
    require(len(x)>0 and np.isfinite(x).all(), 'invalid audio')
    div=math.gcd(RATE,sr)
    return signal.resample_poly(x,RATE//div,sr//div,axis=0)
def inspect_audio(file,out):
    require(file.is_file(),'source not found')
    out.mkdir(parents=True,exist_ok=False)
    mix=out/'reference.wav';decode(file,mix)
    duration=sf.info(mix).duration;require(.1<duration<60*90,'音频时长范围 0.1 秒至 90 分钟')
    observations=[];err=0
    from contextlib import ExitStack
    with ExitStack() as group:
        sinks=[group.enter_context(sf.SoundFile(out/(name+'.wav'),'x',RATE,1,subtype='FLOAT')) for name in ('harmonic','percussive','side')]
        for t in range(0,math.ceil(duration),20):
            st=max(0,t-.5);pad=round((t-st)*RATE);x=waves(mix,st,21)
            span=slice(pad,min(len(x),pad+RATE*20));y=x.mean(1)
            f,tm,S=signal.stft(y,RATE,nperseg=1024,noverlap=864,nfft=2048)
            mag=np.abs(S)
            ht=ndimage.median_filter(mag,(1,15));pt=ndimage.median_filter(mag,(13,1))
            ratio=ht**2/(ht**2+pt**2+1e-15)
            H=S*ratio
            _,h=signal.istft(H,RATE,nperseg=1024,noverlap=864,nfft=2048)
            h=h[:len(y)]
            p=y-h
            err=max(err,float(np.max(np.abs(y-h-p))))
            for dst,src in zip(sinks,(h,p,(x[:,0]-x[:,1])*.5)):dst.write(src[span])
            flux=np.sum(np.maximum(0,np.diff(mag,axis=1,prepend=mag[:,:1])),axis=0)
            for i in range(len(tm)):
                s=round(st+float(tm[i]),4)
                if not t<=s<min(duration,t+20):continue
                cand=np.abs(H[:,i]);peaks=signal.find_peaks(cand)[0]
                peaks=peaks[(peaks>3)&(peaks<300)]
                order=peaks[np.argsort(cand[peaks])[::-1][:6]]
                strong=[b for b in order if cand[b]>.001 and cand[b]>=.10*cand[order[0]]]
                midi=[]
                for b in strong:
                    l,m,r=np.log(cand[b-1:b+2]+1e-10)
                    q=b+float(.5*(l-r)/(l-2*m+r+1e-12))
                    midi.append(round(69+12*math.log2(q*RATE/2048/440),2))
                observations.append([s,round(float(flux[i]),6),*midi])
    with (out/'frames.csv').open('x',newline='',encoding='utf8')as fp:
        w=csv.writer(fp);w.writerow(['seconds','flux']+['peak'+str(k+1)for k in range(6)])
        w.writerows(r+['']*(8-len(r))for r in observations)
    flux=np.array([r[1]for r in observations]);base=ndimage.median_filter(flux,31)
    pulse=signal.find_peaks(flux-base,distance=5,prominence=max(.001,float(np.std(flux)*.7)))[0]
    tempos=[]
    if len(flux)>200:
        z=np.maximum(0,flux-base);data=signal.correlate(z,z,mode='full',method='fft')[len(z)-1:]
        idx=signal.find_peaks(data[:110])[0];idx=idx[idx>=26]
        tempos=[round(6000/float(i),2) for i in idx[np.argsort(data[idx])[::-1][:4]] if data[i]>0]
    result={'sourceSha256':sha(file),'decodedSha256':sha(mix),'seconds':duration,
        'method':'HPSS + side. Shared recording, not independent instruments. Frequency maxima and change peaks are not confirmed notes.',
        'frameStepSec':.01,'onsetCandidates':[observations[i][0] for i in pulse],
        'pulseBpmCandidates':tempos,'reconstructionError':err,'heard':False}
    dump(out/'analysis.json',result);return {'duration':duration,'onsets':len(pulse),'bpm':tempos}

def propose(folder,grid,track,step=240):
    """Suggest a monophonic guide for an explicitly chosen range and meter."""
    require(step in (120,160,240,320,480,960),'step 120/160/240/320/480/960')
    o=read(grid);c=Clock(o)
    require(not o.get('events'),'需要空白时间图，不能覆盖母稿')
    require(len(o['tracks'])==1 and o['tracks'][0]['id']==track and o['tracks'][0]['kind'] in ('keys','voice'),'候选仅适用于单条人声或键盘参考线')
    lo,hi=o.get('range',[48,84]);D=[]
    with (folder/'frames.csv').open(encoding='utf8') as f:
        rows=list(csv.reader(f))[1:]
    strengths=collections.defaultdict(list)
    for row in rows:
        t=c.tick(float(row[0]))
        if not 0<=t<c.t[-1]:continue
        start=c.t[c.idx(t)];q=start+(t-start)//step*step
        ranks=[round(float(n)) for n in row[2:] if n and lo<=float(n)<=hi]
        if ranks:strengths[q].append(ranks[0])
    for q,cands in sorted(strengths.items()):
        n,count=collections.Counter(cands).most_common(1)[0]
        d=min(step,c.t[c.idx(q)+1]-q);frames=100*(c.sec(q+d)-c.sec(q))
        if count<max(2,frames*.40):continue
        if D and D[-1]['n']==n and D[-1]['t']+D[-1]['d']==q:
            D[-1]['d']+=d;continue
        D.append(dict(id=f'idea-{q}',t=q,d=d,n=n,v=74,gate=.95,source='spectral-hint',track=track,status='candidate'))
    o['events']=D;o['evidence']=dict(analysis=sha(folder/'frames.csv'),limitation='Dominant partial only. Listen before accepting; check repeated attacks and missing lines.')
    validate(o);return o

def blind(files,out,start,duration,seed):
    import random
    require(len(files)>=2 and start>=0 and 0<duration<=300,'至少两份对齐音频，每次最多 300 秒')
    out.mkdir(parents=True,exist_ok=False)
    public=out/'anonymous';public.mkdir()
    order=list(files[1:]);random.Random(seed).shuffle(order)
    nsamp=min([round(duration*RATE)]+[round((sf.info(p).duration-start)*RATE)for p in files])
    require(nsamp>0,'empty')
    mapping=[]
    for at,path in enumerate([files[0],*order]):
        original=sha(path)
        y=waves(path,start,nsamp/RATE)[:nsamp]
        require(y.shape[1] in (1,2),'请提供已核对的单声道或双声道音频')
        gain=min(.91/max(1e-6,float(abs(y).max())),.095/max(1e-7,float(np.sqrt(np.mean(y*y)))))
        name='Q' if not at else f'R{at}'
        clips={}
        for i in range(0,len(y),RATE*16):
            dest=public/f'{name}-{i//(RATE*16):02}.wav'
            sf.write(dest,y[i:i+17*RATE]*gain,RATE)
            clips[dest.name]=sha(dest)
        require(original==sha(path),'切片时音频内容改变')
        mapping.append(dict(label=name,sha256=original,file=path.name,gain=gain,start=start,end=start+len(y)/RATE,
                            channels=int(y.shape[1]),clips=clips))
    dump(out/'reveal.json',mapping)
    return {'clips':len(list(public.glob('*.wav'))),'seconds':nsamp/RATE}

def check_packet(packet):
    mapping=read(packet/'reveal.json')
    require(isinstance(mapping,list) and len(mapping)>=2,'盲听映射缺件')
    expected={}
    for i,item in enumerate(mapping):
        label=f'R{i}' if i else 'Q'
        require(item['label']==label and item.get('clips'),'缺少切片指纹，旧包请重新制题')
        for j in range(len(item['clips'])):
            key=f'{label}-{j:02}.wav'
            expected[key]=item['clips'][key]
    clips=packet/'anonymous'
    require({p.name for p in clips.iterdir()}==set(expected) and
            all(sha(clips/k)==v for k,v in expected.items()),'匿名切片缺失或内容变化，请重新听审')
    return mapping

import collections
