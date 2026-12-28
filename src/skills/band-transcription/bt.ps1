#requires -Version 5.1
$ErrorActionPreference='Stop'
if ($args.Count -lt 2) { throw '用法：.\bt.ps1 工作区 命令 [参数]。首次试用 .\bt.ps1 .\练习 demo A 版本01' }
$ws=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath([string]$args[0])
$callArgs=$args[1..($args.Count-1)]
$base=Join-Path $ws '.bt'
$info=Join-Path $base 'runtime.json'
$setup=Join-Path $PSScriptRoot 'environment\setup.ps1'
$command=$callArgs[0]
if ($command -eq 'doctor') { & $setup -Workspace $ws -Check; return }
if ($command -eq 'setup') { & $setup -Workspace $ws -Offline:($callArgs -contains '--offline'); return }
if (!(Test-Path -LiteralPath $info)) {
    if ($command -in 'verify','audit','compare','status','inspect-score','relisten','check-gp','fetch','stems','-h','--help' -or $callArgs -contains '--help' -or $callArgs -contains '-h') {
        throw '此操作不会自动安装。请先执行 setup。'
    }
    & $setup -Workspace $ws
}
$rt=[IO.File]::ReadAllText($info) | ConvertFrom-Json
$dir=Split-Path -Parent $rt.node_path
if ((Split-Path -Leaf $dir) -notmatch '^r[0-9a-f]{10}$' -or (Split-Path -Parent $dir) -ne $base) {
    throw '运行目录已迁移或指针无效。先执行 setup --offline 重建。'
}
foreach ($key in 'python','node','node_path','musescore') {
    $suffix=@{python='python\python.exe';node='node\node.exe';node_path='node_modules';musescore='muse\bin\MuseScore4.exe'}[$key]
    if ($rt.$key -ne (Join-Path $dir $suffix) -or !(Test-Path -LiteralPath $rt.$key)) {
        throw "缺失或异常组件 $key 。请执行 setup 重新校验。"
    }
}
$previous=@{}
$tmp=Join-Path $base 'tmp'
$vars=@{BT_WORK=$ws;BT_NODE=$rt.node;NODE_PATH=$rt.node_path;BT_MUSESCORE=$rt.musescore
    PATH="$env:SystemRoot\System32;$env:SystemRoot";TEMP=$tmp;TMP=$tmp;TMPDIR=$tmp;NODE_OPTIONS=$null
    NODE_COMPILE_CACHE=$null;IMAGEIO_FFMPEG_EXE=$null;CUDA_VISIBLE_DEVICES='-1';OPENBLAS_NUM_THREADS='1'}
try {
    foreach($k in $vars.Keys){
        $previous[$k]=[Environment]::GetEnvironmentVariable($k,'Process')
        [Environment]::SetEnvironmentVariable($k,$vars[$k],'Process')
    }
    & $rt.python -I -B -X utf8 (Join-Path $PSScriptRoot 'scripts\bt.py') @callArgs
    if ($LASTEXITCODE) { throw "BandTranscriber 执行失败，退出码 $LASTEXITCODE。上方保留了出错位置。" }
} finally {
    foreach($k in $previous.Keys){ [Environment]::SetEnvironmentVariable($k,$previous[$k],'Process') }
}
