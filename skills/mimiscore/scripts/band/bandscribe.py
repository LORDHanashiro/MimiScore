"""Optional verified portable GPU adapter. No weight download, uploads or replacement of managed files."""
import json, os, shutil, subprocess, time
from pathlib import Path
from .model import dump, require, sha, read
from .observer import plain, observe

# Versioned GPU release, the upstream registry and the six local files for its lightweight path.
PIN={
 'bandscribe-cli.exe':'260f86a3892d2e6aabd8c8b6671400e88b2ba7f232b0aa6a2c2a1b20c35e887e',
 'models/registry.yaml':'0a122bcd8f4075e47ca89b8a8c0309925d4b80ddc9c248791e5373fc5058f564',
 'models/defaults.yaml':'98da992ebc90f251e1eed1ef4c6a72dcd7b2f89e6682e13cddad17cddab9d4f6'}
WEIGHTS={
 'cuda_cublas/cublas64_13.dll':'3a9a8abd59316ef56bec6c01422639466a213443144fa25e1a9862c1b40a7584',
 'cuda_cublas/cublasLt64_13.dll':'181e99b9c839cd665afdcc9181959957d68d559b34b89f05b385a2a613b80337',
 'adtof/adtof_frame_rnn.onnx':'189ca3c2bc7339a5f0fdc0bb11069d4bcc4faFabd142e945228c368c379b6227'.lower(),
 'beat_this/final0.ckpt':'8c328b45f59d8dd3dff219253ff6a8d6482be57d0133a29140e2febbF8eb8331'.lower(),
 'dettato/transcriber.onnx':'b1ddbe0e64eeec21c1e745b2ea8af40c5da11abacde10e356d76868b3b189e11',
 'htdemucs_6s/5c90dfd2-34c22ccb.th':'34c22ccb381c6f9fdbf324f04e1e2fe21aaaf293f5ded163a162697ff9a02ddd'}
def adapter_id():
    return {f:sha(Path(__file__).with_name(f)) for f in ('bandscribe.py','observer.py')}

def check(root,rel,expected):
    p=root/rel
    require(p.is_file() and plain(p) and p.resolve().is_relative_to(root.resolve()) and sha(p)==expected,
            '缺少或指纹不符 '+rel+'，请核实官方便携包与已授权缓存。也可使用 observe 或基础 analyze。')
    return p

def run(audio,output,runtime,models,grid='auto',drums=False,resume=False):
    if resume:
        receipt=output/'receipt.json'
        ev=output/'observations.json'
        require(receipt.is_file() and ev.is_file(),'上次尚未完成。若 result 完整可用 observe 另存，否则用新输出目录')
        old=read(receipt)
        require(old['drumsOnly']==drums and old['grid']==grid and old['tool']==PIN
                and old['audio']==sha(audio) and old['sha256']==sha(ev),'参数、输入或候选改变，不复用')
        evidence=read(ev)
        require(old['models']=={k:v for k,v in WEIGHTS.items() if not drums or not k.startswith('dettato/')}
                and old.get('adapter')==adapter_id(),'工具或模型清单变化，使用新目录')
        for name,h in evidence['files'].items():
            require(not Path(name).is_absolute() and '..' not in Path(name).parts and ':' not in name,'来源路径错误')
            check(output/'result',name,h)
        return dict(reused=True,sha256=old['sha256'],scope='仅复用已核验的观察与来源数据，不检查其他试听与导出')
    require(runtime and models,'首次调用需指定 --runtime 与 --models，或直接读已有观察')
    require(not output.exists(),'输出目录已存在，请选择新运行号')
    require(audio.is_file() and plain(audio) and audio.suffix.lower()=='.wav','请使用已核实本地 WAV 副本')
    for p in (runtime,models):
        require(p.is_dir() and not output.is_relative_to(p),'运行目录不得放进外部程序或模型缓存')
    for rel,h in PIN.items():check(runtime,rel,h)
    needed={k:v for k,v in WEIGHTS.items() if not drums or not k.startswith('dettato/')}
    for rel,h in needed.items():check(models,rel,h)
    start=time.monotonic()
    work=output/'private'
    work.mkdir(parents=True)
    cache=work/'models'
    for rel,h in needed.items():
        to=cache/rel
        to.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(models/rel,to)
        check(cache,rel,h)
    env={k:v for k,v in os.environ.items() if k.upper() in
         {'SYSTEMROOT','WINDIR','SYSTEMDRIVE','COMSPEC','PATHEXT','PROCESSOR_ARCHITECTURE','NUMBER_OF_PROCESSORS','PROGRAMFILES','PROGRAMFILES(X86)'}}
    for k in ('TEMP','TMP','TMPDIR','HOME','USERPROFILE','LOCALAPPDATA','APPDATA','PROGRAMDATA',
              'CUDA_CACHE_PATH','BANDSCRIBE_PROJECTS','BANDSCRIBE_CONTRIBUTION_DIR','BANDSCRIBE_SHARED_DIR'):
        folder=work/k
        folder.mkdir()
        env[k]=str(folder)
    config=work/'instrument.json'
    env.update(PATH=os.pathsep.join(map(str,[runtime,runtime/'audiocpp',runtime/'ffmpeg',Path(os.environ['SystemRoot'])/'System32',os.environ['SystemRoot']])),
               BANDSCRIBE_INSTRUMENT_SETTINGS=str(config),BANDSCRIBE_MODEL_CACHE=str(cache),HF_HUB_OFFLINE='1',
               HF_HUB_DISABLE_TELEMETRY='1',HTTPS_PROXY='http://127.0.0.1:1',HTTP_PROXY='http://127.0.0.1:1',ALL_PROXY='http://127.0.0.1:1')
    cli=runtime/'bandscribe-cli.exe'
    if grid!='auto':
        cfg=json.loads(subprocess.run([cli,'config','get','--defaults'],cwd=work,env=env,capture_output=True,
                                      timeout=45,check=True).stdout)
        next(i for i in cfg['instruments'] if i['family']=='drums')['quantization']['grid']=grid
        dump(config,cfg)
    dest=output/'result'
    cmd=[cli,'transcribe',audio,'--root',runtime,'--profile','lightweight','--title','Local',
         '--out',dest,'--json']
    if drums:cmd+=['--instruments','drums']
    h=sha(audio)
    with (work/'cli.json').open('xb')as log,(work/'stages.log').open('xb')as err:
        cp=subprocess.run(cmd,cwd=work,env=env,stdout=log,stderr=err,timeout=7200)
    require(cp.returncode==0,'BandScribe 未完成，检查 private/stages.log。保留现场，可用 analyze 继续。')
    require(sha(audio)==h,'音频已改变，请另开目录')
    report=observe(audio,dest,output/'observations.json')
    report.update(adapter=adapter_id(),elapsed=round(time.monotonic()-start,3),grid=grid,drumsOnly=drums,
                  profile='lightweight',tool=PIN,models=needed)
    dump(output/'receipt.json',report)
    return report
