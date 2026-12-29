"""Read-only BandScribe 0.6.0 observations. No paths or instructions from a manifest are followed."""
from fractions import Fraction
from pathlib import Path
import bisect, hashlib, json, re
from .model import require, number, sha, dump, hashobj

FAMILIES={'vocals':'voice','piano':'keys','bass':'bass','drums':'drums','guitar':'guitar','other':'other'}
LIMIT=64*1024*1024

def plain(p):
    return not p.is_symlink() and not (getattr(p.lstat(),'st_file_attributes',0)&1024)

def snapshot(p, hashes, base):
    require(p.resolve().is_relative_to(base.resolve()) and plain(p) and plain(p.parent)
            and p.is_file() and p.stat().st_size<=LIMIT, '需要本地常规 JSON 文件，单件最多 64 MiB '+p.name)
    data=p.read_bytes()
    require(len(data)<=LIMIT,'文件过大')
    hashes[p.relative_to(base).as_posix()]=hashlib.sha256(data).hexdigest()
    return json.loads(data)

def quarter(value):
    require(isinstance(value,str) and re.fullmatch(r'\d{1,10}/[1-9]\d{0,8}',value),'四分音符分数无效')
    return Fraction(value)

def timeline(bars):
    require(isinstance(bars,list) and 0<len(bars)<=15000,'小节表无效')
    xs,ys,starts,lengths=[],[],[],[]
    total=Fraction()
    for i,b in enumerate(bars):
        n,d=b['numerator'],b['denominator']
        require(type(n) is int and type(d) is int and 0<n<=255 and d in (1,2,4,8,16,32)
                and b['index']==i and quarter(b['start_q'])==total,'小节编号或拍长不连续')
        ts=b['beat_times']
        require(len(ts)==n+1 and all(number(t) and -60<=t<=6000 for t in ts)
                and all(t<u for t,u in zip(ts,ts[1:])) and (not i or abs(end-ts[0])<=.001)
                and abs(ts[0]-b['start_time'])<=.001 and abs(ts[-1]-b['end_time'])<=.001,
                '小节起点与实测拍点矛盾')
        end=ts[-1]
        starts.append(total);lengths.append(Fraction(4*n,d))
        for beat,t in enumerate(ts[:-1]):
            xs.append(total+Fraction(4*beat,d));ys.append(t)
        total+=lengths[-1]
    xs.append(total);ys.append(end)
    def sec(q):
        require(0<=q<=total,'音符超出节拍图')
        i=min(len(xs)-2,bisect.bisect_right(xs,q)-1)
        return ys[i]+float((q-xs[i])/(xs[i+1]-xs[i]))*(ys[i+1]-ys[i])
    return starts,lengths,sec

def note(uid,role,n,t,end,confidence=None,**extra):
    require(isinstance(uid,str) and 1<=len(uid)<=240 and role in FAMILIES.values()
            and type(n) is int and 0<=n<=127 and number(t) and number(end)
            and -60<=t<end<=6000 and (confidence is None or number(confidence) and 0<=confidence<=1),
            '观察音符的标识、角色、音高、起止或置信度无效')
    return dict(id=uid,role=role,pitch=n,on=t,end=end,confidence=confidence,**extra)

def duration_of(audio,claimed):
    import soundfile as sf
    meta=sf.info(audio)
    require(meta.format in ('WAV','WAVEX','RF64','FLAC') and 0<meta.duration<=5400 and
            number(claimed) and abs(meta.duration-claimed)<=.001,
            '需要原始 WAV/FLAC，时长必须与观测清单吻合')
    return meta.duration

def observe(audio,folder,out):
    hashes={}
    def fetch(rel):return snapshot(folder/rel,hashes,folder)
    m=fetch('manifest.json')
    require(m['status']=='done' and m['bandscribe_version']=='0.6.0','需要完成的 BandScribe 0.6.0 结果')
    h=sha(audio)
    require(m['audio']['sha256'].lower()==h,'录音指纹不符，不能用不同版本的音轨互证')
    duration=duration_of(audio,m['audio']['duration'])
    a=fetch('analysis.json')
    s=fetch('score.json')
    require(s['schema_version']==1 and len(a['bars'])==len(s['bars']),'分析与记谱小节数异常')
    starts,lengths,sec=timeline(s['bars'])
    bars=[]
    for t,b in zip(a['bars'],s['bars']):
        require(all(t[k]==b[k] for k in ('index','numerator','denominator')) and
                abs(t['start_time']-b['start_time'])<.001,'分析与谱面时钟冲突')
        bars.append({k:b[k] for k in ('numerator','denominator','start_time','end_time','beat_times')})
    q=[]
    for i,tr in enumerate(s['tracks']):
        role=FAMILIES[tr['family']]
        for j,n in enumerate(tr['notes']):
            k=n['bar'];pos=quarter(n['pos_q']);length=quarter(n['dur_q'])
            require(type(k) is int and 0<=k<len(bars) and pos<lengths[k] and length>0,'音符起点或时值越界')
            onset=starts[k]+pos
            q.append(note(f'q{i}-{j}',role,n['pitch'],sec(onset),sec(onset+length),
                     n.get('conf'),track='lane-'+str(i),detected=n['onset'] if number(n.get('onset')) else None,bar=k+1))
    from collections import Counter
    counts=Counter(x['role']for x in q)
    require(all(counts[role]==m['summary']['tracks'].get(key,0) for key,role in FAMILIES.items()),
            '清单与实际分轨数量不一致')
    layers={'written':q}
    require(plain(folder/'notes'),'不读取链接目录')
    for p in sorted((folder/'notes').glob('*.json')):
        key=p.stem
        if not re.fullmatch(r'(?:final|raw_(?:adtof|dettato))_(?:bass|drums|guitar(?:_part[12])?|piano|other|vocals)',key):
            continue
        data=fetch('notes/'+p.name)
        require(isinstance(data,list) and len(data)<=200000,'观测数量异常')
        layers[key]=[note(f'{key}-{j}',FAMILIES[n['instrument']],n['pitch'],n['onset'],n['offset'],n.get('conf'))
                     for j,n in enumerate(data)]
    require(len(layers)>1,'未找到可复查的原始或量化前观察')
    require(all(sha(folder/f)==x for f,x in hashes.items()) and sha(audio)==h,'读取时输入已变化')
    requested=sorted({FAMILIES[k] for k in m['config']['instruments']})
    require(set(counts)<=set(requested),'乐器范围与落谱不一致')
    sections=[{k:v for k,v in z.items() if k in ('start_bar','start_time','confidence') and number(v)}
              for z in a.get('sections',[])]
    key={k:v for k,v in (a.get('key') or {}).items()
         if (k in ('fifths','tonic','correlation','margin') and number(v)) or (k=='mode' and v in ('major','minor'))}
    doc=dict(schema='bt-evidence/1',source='BandScribe 0.6.0',audio=h,duration=duration,
             files=hashes,clock=bars,sections=sections,key=key,bpm=a.get('global_bpm') if number(a.get('global_bpm')) else None,
             requested=requested,externalWarnings=len(m.get('warnings',[])),warnings=[],layers=layers,independent=False)
    if bars[0]['start_time']<0:
        doc['warnings'].append('拍点推算含负秒弱起，保留推算值。负时刻的音不计入录音匹配，先复听检查。')
    dump(out,doc)
    return dict(sha256=sha(out),audio=h,bpm=doc['bpm'],bars=len(bars),layers={k:len(v) for k,v in layers.items()},
                note='原始检测、量化前与落谱共用来源。拍点候选须听校，未修改母稿。')
