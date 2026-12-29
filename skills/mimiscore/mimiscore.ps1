#requires -Version 5.1
# MimiScore | Free for personal, non-commercial use only. See LICENSE.
# MimiScore | 仅限个人非商业用途免费使用。详见 LICENSE。
$ErrorActionPreference='Stop'
if ($args.Count -lt 2 -or [string]::IsNullOrWhiteSpace($args[0])) { throw '用法：.\mimiscore.ps1 工作区 命令 [参数]。首次试用 .\mimiscore.ps1 .\练习 demo A 版本01' }
$ws=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath([string]$args[0])
$callArgs=@($args[1..($args.Count-1)])
$base=Join-Path $ws '.bt'
$info=Join-Path $base 'runtime.json'
$tmp=Join-Path $base 'tmp'
$setup=Join-Path $PSScriptRoot 'environment\setup.ps1'
$command=$callArgs[0]

function Assert-PlainPath([string]$Path) {
    if ((Test-Path -LiteralPath $Path) -and
        ([IO.File]::GetAttributes($Path) -band [IO.FileAttributes]::ReparsePoint)) {
        throw "工作区内不允许链接或联接点 $Path"
    }
}

# Before Python is available, accept only a complete request for a bundled demo.
function Assert-FirstDemo([object[]]$Values) {
    $usage='用法：demo A 或 B，后接工作区内的输出目录，可选 --resume 和 --until 01_master、02_audio、03_gp 或 04_print。'
    $pos=@()
    $until=$false
    for ($i=1; $i -lt $Values.Count; $i++) {
        $v=[string]$Values[$i]
        if ($v -ceq '--resume') { throw '续跑需要已安装的环境。请先执行 setup --offline，成功后再续跑。' }
        if ($v -cmatch '^--until(?:=(.*))?$' -and !$until) {
            $until=$true
            if ($v -ceq '--until') { $i++; $stage=$Values[$i] } else { $stage=$Matches[1] }
            if ($stage -cnotin '01_master','02_audio','03_gp','04_print') { throw $usage }
            continue
        }
        if ($v.StartsWith('-') -or [string]::IsNullOrWhiteSpace($v)) { throw $usage }
        $pos+=$v
    }
    if ($pos.Count -ne 2 -or $pos[0] -cnotin 'A','B') { throw $usage }
    $out=[IO.Path]::GetFullPath([IO.Path]::Combine($ws,$pos[1])).TrimEnd('\')
    $prefix=$ws.TrimEnd('\')+'\'
    if (!$out.StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase) -or
        $out -eq $base -or $out.StartsWith($base+'\',[StringComparison]::OrdinalIgnoreCase)) {
        throw '练习输出目录须在工作区内，不能写入环境目录。'
    }
    foreach ($segment in $out.Substring($prefix.Length).Split('\')) {
        if (!$segment -or $segment.IndexOfAny([IO.Path]::GetInvalidFileNameChars()) -ge 0 -or
            $segment -match '[. ]$|^(?:con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\.|$)') {
            throw '练习输出路径包含无效的 Windows 名称。'
        }
    }
    if (Test-Path -LiteralPath $out) { throw '练习输出已存在，请选新目录或核对 --resume。' }
}

if ($command -ceq 'doctor') {
    if ($callArgs.Count -ne 1) { throw '用法：doctor（不接受额外参数）。' }
    & $setup -Workspace $ws -Check
    return
}
if ($command -ceq 'setup') {
    if ($callArgs.Count -gt 2 -or ($callArgs.Count -eq 2 -and $callArgs[1] -cne '--offline')) {
        throw '用法：setup [--offline]。未执行安装。'
    }
    & $setup -Workspace $ws -Offline:($callArgs.Count -eq 2)
    return
}
foreach ($p in @($ws,$base,$info,$tmp)) { Assert-PlainPath $p }
if (!(Test-Path -LiteralPath $info)) {
    if ($command -cne 'demo') { throw '此操作不会自动安装。请先执行 setup，或用 demo A 版本01 完成首次试用。' }
    Assert-FirstDemo $callArgs
    & $setup -Workspace $ws
}
if (![IO.Directory]::Exists($tmp)) { throw '缺少 .bt\tmp 临时目录，请执行 setup --offline 修复。' }
$rt=[IO.File]::ReadAllText($info) | ConvertFrom-Json
$dir=Split-Path -Parent $rt.node_path
if ((Split-Path -Leaf $dir) -notmatch '^r[0-9a-f]{10}$' -or (Split-Path -Parent $dir) -ne $base) {
    throw '运行目录已迁移或指针无效。先执行 setup --offline 重建。'
}
Assert-PlainPath $dir
foreach ($part in 'python','node','muse','muse\bin') { Assert-PlainPath (Join-Path $dir $part) }
foreach ($key in 'python','node','node_path','musescore') {
    $suffix=@{python='python\python.exe';node='node\node.exe';node_path='node_modules';musescore='muse\bin\MuseScore4.exe'}[$key]
    if ($rt.$key -ne (Join-Path $dir $suffix) -or !(Test-Path -LiteralPath $rt.$key)) {
        throw "缺失或异常组件 $key 。请执行 setup 重新校验。"
    }
    Assert-PlainPath $rt.$key
}
$previous=@{}
$vars=@{BT_WORK=$ws;BT_PYTHON=$rt.python;BT_NODE=$rt.node;NODE_PATH=$rt.node_path;BT_MUSESCORE=$rt.musescore
    PATH="$env:SystemRoot\System32;$env:SystemRoot";TEMP=$tmp;TMP=$tmp;TMPDIR=$tmp;NODE_OPTIONS=$null
    NODE_COMPILE_CACHE=$null;IMAGEIO_FFMPEG_EXE=$null;CUDA_VISIBLE_DEVICES='-1';OPENBLAS_NUM_THREADS='1'}
try {
    foreach($k in $vars.Keys){
        $previous[$k]=[Environment]::GetEnvironmentVariable($k,'Process')
        [Environment]::SetEnvironmentVariable($k,$vars[$k],'Process')
    }
    & $rt.python -I -B -X utf8 (Join-Path $PSScriptRoot 'scripts\mimiscore.py') @callArgs
    if ($LASTEXITCODE) { throw "MimiScore 执行失败，退出码 $LASTEXITCODE。上方保留了出错位置。" }
} finally {
    foreach($k in $previous.Keys){ [Environment]::SetEnvironmentVariable($k,$previous[$k],'Process') }
}
