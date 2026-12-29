#requires -Version 5.1
# MimiScore | Free for personal, non-commercial use only. See LICENSE.
# MimiScore | 仅限个人非商业用途免费使用。详见 LICENSE。
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][ValidateNotNullOrEmpty()][string]$Workspace,
    [switch]$Offline,
    [switch]$Check
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0

# Never rely on an existing interpreter, a package manager, or the author's paths.
$lockFile = Join-Path $PSScriptRoot 'windows-x64.lock.json'
$spec = [IO.File]::ReadAllText($lockFile) | ConvertFrom-Json
$ws = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Workspace)
$bt = Join-Path $ws '.bt'
$cache = Join-Path $bt 'cache'
$pointer = Join-Path $bt 'runtime.json'
$tool = Join-Path $PSScriptRoot 'prepare.py'
$utf8 = New-Object System.Text.UTF8Encoding($false)
$nonce = [Guid]::NewGuid().ToString('N').Substring(0,10)
$previous = @{}

function Assert-LocalPath([string]$Path) {
    if ((Test-Path -LiteralPath $Path) -and
        (([IO.File]::GetAttributes($Path) -band [IO.FileAttributes]::ReparsePoint) -ne 0)) {
        throw "请在普通本地目录重试，工作区内不允许链接或联接点 $Path"
    }
}
function Get-Digest([string]$Path) {
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}
function Test-Package([string]$Path, $Package) {
    Assert-LocalPath $Path
    return ([IO.File]::Exists($Path) -and (Get-Item -LiteralPath $Path).Length -eq $Package.size -and
        (Get-Digest $Path) -eq $Package.sha256)
}
function Set-AtomicFile([string]$From, [string]$To) {
    if ([IO.File]::Exists($To)) {
        [IO.File]::Replace($From,$To,[NullString]::Value)
    } else {
        [IO.File]::Move($From,$To)
    }
}
function Get-VerifiedPackages {
    $need = @()
    foreach ($p in $spec.packages) {
        if ($p.file -notmatch '^[A-Za-z0-9][A-Za-z0-9_.+-]*$' -or $p.url -notlike 'https://*' -or
            $p.sha256 -notmatch '^[a-f0-9]{64}$') { throw '安装清单损坏，请重新取得工具包。' }
        if (-not (Test-Package (Join-Path $cache $p.file) $p)) {
            $need += $p
            Write-Host ("缺失或校验失败  {0} {1}  {2:N2} MiB  {3}" -f $p.name,$p.version,($p.size/1MB),$p.purpose)
        }
    }
    if (-not $need.Count) { Write-Host '全部缓存校验通过，无需联网。'; return }
    $size = ($need | Measure-Object -Property size -Sum).Sum
    Write-Host ("需下载 {0} 件，共 {1:N1} MiB，存入 {2}。其余已校验资源将复用。" -f $need.Count,($size/1MB),$cache)
    if ($Offline) { throw '离线缓存不全。请联网后去掉 -Offline 重试，或复制同版完整 .bt\cache 后重试。' }

    [void][IO.Directory]::CreateDirectory($cache)
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    foreach ($p in $need) {
        $dest = Join-Path $cache $p.file
        for ($attempt=1; $attempt -le 3; $attempt++) {
            $temp = "$dest.$nonce.$attempt.part"
            $client = New-Object Net.WebClient
            $client.Headers['User-Agent'] = 'MimiScore/1.1 (Windows x64)'
            try {
                Write-Host "下载 $($p.file)  ($attempt/3)"
                $client.DownloadFile($p.url,$temp)
                if (-not (Test-Package $temp $p)) {
                    throw [IO.InvalidDataException]::new('下载长度或 SHA-256 不匹配')
                }
                Set-AtomicFile $temp $dest
                Write-Host "SHA-256 OK  $($p.file)"
                break
            } catch {
                $err = $_.Exception.GetBaseException().GetType().Name
                Write-Warning "$($p.file) 下载或校验失败 ($err)。未启用损坏文件。"
                if ($attempt -eq 3) {
                    throw "请检查网络和剩余空间后重试。已验证资源保留。缺件 $($p.file) 用于 $($p.purpose)，来源 $($p.url)"
                }
                Start-Sleep -Seconds $attempt
            } finally { $client.Dispose() }
        }
    }
}

# Relative paths, ordinal order and unmodified file bytes make each group
# independently verifiable before running any downloaded code.
function Get-TreeDigest([string]$Root) {
    $dirs = New-Object 'System.Collections.Generic.Stack[string]'
    $files = New-Object 'System.Collections.Generic.List[string]'
    $dirs.Push($Root)
    while ($dirs.Count) {
        foreach ($path in [IO.Directory]::EnumerateFileSystemEntries($dirs.Pop())) {
            $attrs = [IO.File]::GetAttributes($path)
            if ($attrs -band [IO.FileAttributes]::ReparsePoint) { throw "发现链接 $path" }
            if ($attrs -band [IO.FileAttributes]::Directory) { $dirs.Push($path) }
            else { $files.Add($path) }
        }
    }
    $files.Sort([StringComparer]::Ordinal)
    $sum = [Security.Cryptography.SHA256]::Create()
    $text = New-Object Text.StringBuilder
    try {
        foreach ($path in $files) {
            $stream = [IO.File]::OpenRead($path)
            try { $hash = $sum.ComputeHash($stream) } finally { $stream.Dispose() }
            [void]$text.Append($path.Substring($Root.Length + 1)).Append('|').Append([Convert]::ToBase64String($hash)).Append([char]10)
        }
        return [Convert]::ToBase64String($sum.ComputeHash($utf8.GetBytes($text.ToString())))
    } finally { $sum.Dispose() }
}

function Assert-Installed([string]$Root) {
    Assert-LocalPath $Root
    foreach ($part in $spec.installed.PSObject.Properties) {
        $dir = Join-Path $Root $part.Name
        Assert-LocalPath $dir
        if (-not [IO.Directory]::Exists($dir) -or (Get-TreeDigest $dir) -cne $part.Value) {
            throw "组件缺件或校验不通过 $dir 。请重新运行 setup.ps1，缓存完整时可加 -Offline。"
        }
    }
}

function Get-RuntimeMap([string]$Root) {
    return [ordered]@{
        python = Join-Path $Root 'python\python.exe'
        node = Join-Path $Root 'node\node.exe'
        node_path = Join-Path $Root 'node_modules'
        musescore = Join-Path $Root 'muse\bin\MuseScore4.exe'
    }
}

function Test-ActiveRuntime {
    if (-not [IO.File]::Exists($pointer)) {
        if ($Check) { throw "尚未安装，缺少 $pointer 。先运行 setup.ps1 -Workspace 指定当前工作区，首次安装需要联网或完整缓存。" }
        return $false
    }
    try {
        $active = [IO.File]::ReadAllText($pointer) | ConvertFrom-Json
        $id = [IO.Path]::GetFileName([IO.Path]::GetDirectoryName([string]$active.node_path))
        if ($id -notmatch '^r[0-9a-f]{10}$') { throw '运行路径不符合规则。' }
        $dir = Join-Path $bt $id
        $expected = Get-RuntimeMap $dir
        foreach ($name in $expected.Keys) {
            if ($active.$name -ne $expected[$name]) { throw "工作区位置或配置有变化 $name" }
        }
        Write-Host "正在校验已装组件 $dir"
        Assert-Installed $dir
    } catch {
        if ($Check) { throw }
        Write-Warning "原环境不可复用，将独立重建。$($_.Exception.Message)"
        return $false
    }
    if (-not [IO.Directory]::Exists($tmp)) {
        if ($Check) { throw '缺少 .bt\tmp 临时目录，请执行 setup --offline 修复。' }
        [void][IO.Directory]::CreateDirectory($tmp)
    }
    & $expected.python -I -B -X utf8 $tool check $dir $lockFile $cache $tmp | Out-Host
    if ($LASTEXITCODE) { throw '自检失败。请核对上方组件和 Windows x64 运行环境。' }
    return $true
}

function Install-PrivateRuntime {
    Get-VerifiedPackages
    $dir = Join-Path $bt "r$nonce"
    if ([IO.Directory]::Exists($dir)) { throw "目标路径已占用 $dir" }
    [void][IO.Directory]::CreateDirectory($dir)
    [void][IO.Directory]::CreateDirectory($tmp)
    $map = Get-RuntimeMap $dir
    $cp = $spec.packages | Where-Object { $_.kind -eq 'python' }
    $archive = Join-Path $cache $cp.file
    $tar = Join-Path $env:SystemRoot 'System32\tar.exe'
    if (-not [IO.File]::Exists($tar)) { throw "缺少系统 tar.exe。需要含 tar.exe 的 Windows 10 或 11 x64。" }
    Write-Host "在 $dir 解包并自检，仅使用 CPU。"
    & $tar -xf $archive -C $dir
    if ($LASTEXITCODE) { throw '解包 Python 失败。请检查目录写权限、路径长度与剩余空间。' }
    & $map.python -I -B -X utf8 $tool install $dir $lockFile $cache $tmp
    if ($LASTEXITCODE) { throw '环境尚未启用。请检查上方组件错误，修复后重试，将复用已通过校验的缓存。' }
    Write-Host '正在核对全部组件文件，完成前不会切换运行环境。'
    Assert-Installed $dir
    $temp = "$pointer.$nonce.part"
    [IO.File]::WriteAllText($temp,($map | ConvertTo-Json),$utf8)
    Set-AtomicFile $temp $pointer
}

if (-not [Environment]::Is64BitProcess -or $env:PROCESSOR_ARCHITECTURE -ne 'AMD64') {
    throw '此清单仅支持 Windows x64，请使用 64 位 Windows PowerShell 5.1 或 PowerShell 7。'
}
if ($spec.format -ne 1) { throw '安装清单版本不支持。' }
foreach ($p in @($ws,$bt,$cache,$pointer)) { Assert-LocalPath $p }
$tmp = Join-Path $bt 'tmp'
Assert-LocalPath $tmp
if ([IO.File]::Exists($tmp)) { throw '.bt\tmp 已被文件占用，请保留原文件并另行处理后再试。' }
$tls = [Net.ServicePointManager]::SecurityProtocol
$vars = @{
    TEMP=$tmp; TMP=$tmp; TMPDIR=$tmp; PYTHONDONTWRITEBYTECODE='1'
    NODE_PATH=$null; NODE_OPTIONS=$null; NODE_COMPILE_CACHE=$null
    IMAGEIO_FFMPEG_EXE=$null; OPENBLAS_NUM_THREADS='1'
    CUDA_VISIBLE_DEVICES='-1'; PATH="$env:SystemRoot\System32;$env:SystemRoot"
}
try {
    foreach ($key in $vars.Keys) {
        $previous[$key] = [Environment]::GetEnvironmentVariable($key,'Process')
        [Environment]::SetEnvironmentVariable($key,$vars[$key],'Process')
    }
    if (-not (Test-ActiveRuntime)) { Install-PrivateRuntime }
    if (-not (Test-Path -LiteralPath "$env:SystemRoot\Fonts\msyh.ttc")) {
        Write-Warning '未检测到微软雅黑。中文谱名、唱词或注释可能回退或缺字，请检查校样并选择系统可用的中文字体。'
    }
    Write-Host "本地环境通过自检 $pointer"
} finally {
    foreach ($key in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($key,$previous[$key],'Process')
    }
    [Net.ServicePointManager]::SecurityProtocol = $tls
}
