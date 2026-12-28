"""Local player delivery. Consciously exclude private evidence, input mix and work files."""
from pathlib import Path
import html,zipfile
from .pipeline import status,inventory
from .model import read,require,sha,dump

def players(folder,out):
    checked=status(folder,True)
    require(checked['mode']=='export','排练包需要完整导出')
    out.parent.mkdir(exist_ok=True,parents=True)
    master=read(folder/'01_master/master.json')
    tracks=[(t['id'],t['name']) for t in master['tracks']]
    paths={'band.gp':'03_gp/band.gp','score.pdf':'04_print/01_总谱/full.pdf','mix.wav':'02_audio/wav/mix.wav'}
    for k,_ in tracks:paths.update({k+'.pdf':'04_print/02_分谱/'+k+'.pdf',k+'.wav':'02_audio/wav/'+k+'.wav'})
    require(len(paths)==3+len(tracks)*2,'曲目 id 与保留名冲突')
    esc=html.escape
    title=esc(master['title'])
    markup=['<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
        '<title>'+title+'</title><style>body{max-width:44rem;margin:auto;padding:1.4rem;font:18px/1.7 system-ui}audio{width:100%}a{color:#134f80}</style>',
        '<h1>'+title+'</h1>',esc(master['edition'])+' · 内部试排 · <a href="band.gp">多轨 GP</a>']
    for k,name in [('mix','总谱与合奏'),*tracks]:
        pdf='score' if k=='mix' else k
        markup.append(f'<h2><a href="{pdf}.pdf">{esc(name)}</a></h2><audio controls preload="none" src="{k}.wav"></audio>')
    before=inventory(folder)
    with zipfile.ZipFile(out,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for dest,src in paths.items():z.write(folder/src,dest)
        z.writestr('index.html','\n'.join(markup)+'</html>')
        z.writestr('SHA256SUMS.txt',''.join(before[v]+'  '+k+'\n' for k,v in paths.items()))
    with zipfile.ZipFile(out) as z:require(z.testzip() is None,'排练包校验失败')
    require(inventory(folder)==before,'导出期间输入发生变化')
    return dict(entries=len(paths)+2,sha256=sha(out),usage='本地解压后打开 index.html。无原混和私有日志。')
