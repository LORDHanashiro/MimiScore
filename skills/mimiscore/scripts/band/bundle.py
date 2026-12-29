"""Local player delivery. Consciously exclude private evidence, input mix and work files."""
from pathlib import Path
import hashlib,html,tempfile,zipfile
from .pipeline import status,inventory
from .model import read,require,sha
from .actions import rehearsal

def players(folder,out):
    require(not out.resolve().is_relative_to(folder.resolve()),'请将排练包存到导出目录之外')
    require(not out.exists(),'排练包已存在，请换用新名称')
    seal=folder/'complete.json'
    require(seal.is_file(),'尚未封存，不能制作排练包')
    source_hash=sha(seal)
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
    markup.append(rehearsal(master))
    if checked.get('gpReviewRequired'):
        markup.append('<h2>GP 演奏待核</h2><p>部分动作或播放设置需回原录核对。请同时参考纸谱与内部试奏。</p>')
        for item in checked['gpReviewIssues']:
            if type(item.get('bar')) is int and type(item.get('t')) is int:
                markup.append(f"<p>第 {item['bar']} 小节 · tick {item['t']}</p>")
    before=read(seal)['files'] | {'complete.json':source_hash}
    require(sha(seal)==source_hash,'封存记录在读取时发生变化')
    with tempfile.TemporaryDirectory(prefix='.bt-players-',dir=out.parent) as tmp:
        candidate=Path(tmp)/'players.zip'
        with zipfile.ZipFile(candidate,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=4) as z:
            for dest,src in paths.items():z.write(folder/src,dest)
            z.writestr('index.html','\n'.join(markup)+'</html>')
            z.writestr('SHA256SUMS.txt',''.join(before[v]+'  '+k+'\n' for k,v in paths.items()))
        with zipfile.ZipFile(candidate) as z:
            for dest,src in paths.items():
                with z.open(dest) as stream:
                    require(hashlib.file_digest(stream,'sha256').hexdigest()==before[src],
                            '排练包内容与封存不符 '+dest)
            for name in ('index.html','SHA256SUMS.txt'):
                require(z.read(name),'缺少排练说明或清单')
        require(inventory(folder)==before,'导出期间输入发生变化')
        require(not out.exists(),'目标已存在')
        candidate.rename(out)  # Windows refuses to replace a concurrent writer.
    return dict(entries=len(paths)+2,sha256=sha(out),usage='本地解压后打开 index.html。无原混和私有日志。')
