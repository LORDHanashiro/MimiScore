"""Two original etudes. The independent listening key lives in tests/."""
def sample(which):
    if which not in ('A','B'): raise ValueError('Sample must be A or B')
    a=which=='A'
    tracks=[]
    def part(id,name,kind,program,tuning=None):
        tracks.append(dict(id=id,name=name,kind=kind,program=program,**({'tuning':tuning} if tuning else {})))
    part('voice','主唱','voice',53)
    part('lead','吉他一','guitar',29,[40,45,50,55,59,64])
    part('bed','吉他二','guitar',27,[40 if a else 38,45,50,55,59,64])
    part('bass','贝斯','bass',33,[28,33,38,43] if a else [23,28,33,38,43])
    part('kit','鼓','drums',0)
    part('keys','键盘','keys',0)
    if not a:part('back','伴唱','voice',52)
    data=[(4,4,120,3840)]*5 if a else [(6,8,96,480),(6,8,96,2880),(6,8,96,2880),(4,4,112,3840),(4,4,112,3840)]
    bars=[dict(num=x,den=y,bpm=b,ticks=n) for x,y,b,n in data]
    doc=dict(schema='bt/1',title='Glass Steps' if a else 'Ferry Lights',artist='MimiScore',edition='Study '+which,
        transcriber='Codex',ppq=960,offset=0.35,key=0 if a else 2,bars=bars,tracks=tracks,events=[])
    def add(track,m,at,d,n,v=81,string=0,source=None,**attrs):
        t=sum(b['ticks'] for b in bars[:m-1])+at
        e=dict(id=f"{which}-{len(doc['events'])+1:03d}",source=source or track,track=track,t=t,d=d,n=n,v=v,gate=0.94,**attrs)
        if string:
            tu=next(x['tuning'] for x in tracks if x['id']==track)
            e.update(string=string,fret=n-tu[-string])
        doc['events'].append(e)
    if a:
        for at,n,v in [(0,42,91),(960,42,85),(1920,48,100),(2160,38,25),(2400,38,78),(2880,45,96),(3360,43,108)]:add('kit',1,at,240,n,v)
        doc['events'][3]['ghost']=True
        for m in (2,3,4,5):
            for i in range(8):
                add('bass',m,i*480,480,33 if m in (2,4) else (36 if m==3 else 31),93 if i%2==0 else 65,3 if m!=5 else 4)
                add('kit',m,i*480,480,42,76 if i%2==0 else 46)
                if i%2==0:add('kit',m,i*480,480,36 if i%4==0 else 38,96)
            if m in (2,4):
                add('lead',m,0,1920,69,97,1,bend=[[0,0],[0.125 if m==2 else 0.75,2],[1,2]])
                add('lead',m,1920,960,72,85,1)
                add('lead',m,2880,960,69,76,1)
            else:
                for i,n in enumerate(([64,67,69,67] if m==3 else [64,62,60,60])):
                    add('voice',m,i*960,960,n,lyric=['la','li','lo','lu'][i])
                add('keys',m,0,3840,48 if m==3 else 43,65)
                add('keys',m,0,3840,64 if m==3 else 59,58)
        for s,n in [(5,45),(4,52),(3,57)]:add('bed',2,0,7680,n,80,s)
        add('bed',4,0,3840,45,85,5)
        for s,n in [(4,52),(3,57)]:
            add('bed',4,0,1920,n,80,s)
            add('bed',4,1920,1920,n,61,s)
        for t in (0,480,960):add('bed',5,t,480,55,72,4,palmMute=True)
        add('bed',5,1920,1920,43,90,6)
    else:
        add('voice',1,0,480,64,lyric='oh',attack=0.085)
        for m in (2,3):
            add('voice',m,0,1440,66,lyric='ai',targets=[[0,66],[960,69]])
            add('voice',m,1440,480,69,lyric='na')
            add('voice',m,1920,960,66 if m==2 else 64,lyric='la')
            if m==2:
                add('back',2,0,1440,62,57,lyric='ai')
                add('back',2,1440,480,66,61,lyric='na')
            add('bed',m,0,2880,38,80,6)
            add('bed',m,0,2880,45,73,5)
            add('bass',m,0,1440,26,92,5)
            add('bass',m,1440,1440,33,78,3)
            for k in range(6):add('kit',m,k*480,480,[36,42,42,38,42,42][k],90 if k%3==0 else 58)
            add('keys',m,1440,1440,57,70)
        for i,n in enumerate([66,67,69]):add('lead',4,i*320,320,n,90,1)
        add('lead',4,960,960,71,85,1)
        add('lead',4,1920,1920,69,80,1)
        add('lead',5,0,3840,66,86,1,source='answer')
        for m in (4,5):
            for k in range(4):add('kit',m,k*960,960,38 if k%2 else 36,90)
            add('keys',m,0,3840,47 if m==4 else 50,70)
            add('keys',m,0,3840,66,70)
            add('bass',m,0,3840,35 if m==4 else 26,90,3 if m==4 else 5)
            add('bed',m,0,3840,47 if m==4 else 38,80,5 if m==4 else 6)
    doc['events'].sort(key=lambda x:(x['t'],x['id']))
    return doc
