"""Optional local HDemucs inference. The supplied Python environment owns torch."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

import numpy as np
import soundfile as sf


SOURCES = ("drums", "bass", "other", "vocals")
RATE = 44100
BLOCK, STRIDE = 10 * RATE, 7 * RATE


def _format(path):
    info = sf.info(path)
    if (info.format not in ("WAV", "WAVEX", "RF64") or info.samplerate != RATE
            or info.channels != 2 or not 0 < info.frames <= RATE * 90 * 60):
        raise ValueError("需要 44.1 kHz 双声道 WAV，最长 90 分钟。请用 analyze 生成的 reference.wav")
    return info


def _normalization(audio):
    # Use the mid signal as reference. Anti-phase stereo can have a silent mid.
    total = mid_energy = stereo_energy = 0.
    count = 0
    for x in sf.blocks(audio, blocksize=RATE, dtype="float64"):
        if not np.isfinite(x).all():
            raise ValueError("音频含非有限值")
        mid = x.mean(axis=1)
        total += mid.sum()
        mid_energy += np.square(mid).sum()
        stereo_energy += np.square(x).sum() / 2
        count += len(x)
    mean = total / count
    variance = mid_energy / count - mean ** 2
    if variance < 1e-14:
        variance = stereo_energy / count - mean ** 2
    if variance < 1e-14:
        raise ValueError("静音或恒定信号无法分轨")
    return float(mean), float(np.sqrt(variance))


def _split(audio, folder, infer):
    """Overlap-add into a rolling buffer, retaining only the unfinished tail."""
    mean, scale = _normalization(audio)
    window = np.clip((1 - np.abs(np.linspace(-1, 1, BLOCK))) * 4, .0001, 1).astype("float32")
    samples = np.zeros((len(SOURCES), BLOCK, 2), dtype="float32")
    weight = np.zeros(BLOCK, dtype="float32")
    tail = BLOCK - STRIDE
    with sf.SoundFile(audio) as src, ExitStack() as stack:
        sinks = [stack.enter_context(sf.SoundFile(folder / (name + ".wav"), "x", RATE, 2, subtype="FLOAT"))
                 for name in SOURCES]
        for start in range(-RATE, len(src), STRIDE):
            lo, hi = max(0, start), min(len(src), start + BLOCK)
            x = np.zeros((BLOCK, 2), dtype="float32")
            src.seek(lo)
            x[lo-start:hi-start] = (src.read(hi-lo, dtype="float32") - mean) / scale
            estimate = infer(x)
            if estimate.shape != samples.shape or not np.isfinite(estimate).all():
                raise ValueError("模型输出轨数、帧数或数值异常")
            samples += estimate * window[None, :, None]
            weight += window
            stop = hi if hi == len(src) else start + STRIDE
            region = slice(lo-start, stop-start)
            output = samples[:, region] / weight[None, region, None] * scale + mean / len(SOURCES)
            if not np.isfinite(output).all():
                raise ValueError("分轨拼接后含非有限值")
            for sink, block in zip(sinks, output):
                sink.write(block)
            if stop == len(src):
                break
            samples[:, :tail] = samples[:, STRIDE:]
            samples[:, tail:] = 0
            weight[:tail] = weight[STRIDE:]
            weight[tail:] = 0


def _worker(audio, folder, weights, device):
    import torch
    import torchaudio

    if device == "cuda" and not torch.cuda.is_available():
        raise ValueError("所选环境无法使用 CUDA。可显式选择 cpu")
    torch.set_num_threads(4)
    model = torchaudio.models.hdemucs_high(sources=list(SOURCES))
    model.load_state_dict(torch.load(weights, map_location="cpu", weights_only=True), strict=True)
    model.eval().to(device)

    def infer(x):
        batch = torch.from_numpy(x.T.copy()).to(device)[None]
        return model(batch)[0].cpu().numpy().transpose(0, 2, 1)

    with torch.inference_mode():
        _split(audio, Path(folder), infer)
    return dict(python=sys.version.split()[0], torch=torch.__version__, torchaudio=torchaudio.__version__,
                numpy=np.__version__, soundfile=sf.__version__)


def _check_python(path):
    # Check the original spelling before resolve() can hide a link or turn a
    # relative executable into a workspace-selected program.
    if not path.is_absolute() or ".." in path.parts or path.anchor.startswith(("//", "\\\\")):
        raise ValueError("请提供可信隔离环境的本地绝对 python.exe 路径，不支持 UNC")
    if os.name == "nt":
        import ctypes
        if path.name.lower() != "python.exe" or ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 5, 6):
            raise ValueError("解释器必须是本地磁盘上的 python.exe")
    for part in (*reversed(path.parents), path):
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("解释器路径包含链接或重解析点")


def _environment(cache, device):
    # Do not pass user credentials, Python hooks, or the caller's PATH to a
    # separate runtime. Use only system DLL locations and a private profile.
    keys = ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "PATHEXT", "PROGRAMFILES",
            "PROGRAMFILES(X86)", "PROGRAMW6432", "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS")
    env = {key: os.environ[key] for key in keys if key in os.environ}
    if os.name == "nt":
        root = Path(env["SYSTEMROOT"])
        env["PATH"] = os.pathsep.join((str(root / "System32"), str(root)))
    for key in ("TMP", "TEMP", "TMPDIR", "USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA",
                "XDG_CACHE_HOME", "TORCH_HOME", "CUDA_CACHE_PATH", "TORCHINDUCTOR_CACHE_DIR",
                "TRITON_CACHE_DIR", "NUMBA_CACHE_DIR", "MPLCONFIGDIR"):
        env[key] = str(cache)
    env.update(TORCH_FORCE_WEIGHTS_ONLY_LOAD="1", OPENBLAS_NUM_THREADS="1")
    if device == "cpu":
        env["CUDA_VISIBLE_DEVICES"] = "-1"
    elif os.environ.get("CUDA_VISIBLE_DEVICES", "-1") != "-1":
        env["CUDA_VISIBLE_DEVICES"] = os.environ["CUDA_VISIBLE_DEVICES"]
    return env


def separate(audio: Path, out: Path, python: Path, weights: Path, device="cpu") -> dict:
    """Use a caller-selected trusted interpreter and local state dict. Never install or fetch."""
    from .model import dump, require, sha

    require(device in ("cpu", "cuda"), "设备仅支持 cpu 或 cuda")
    _check_python(python)
    for name, path in (("音频", audio), ("解释器", python), ("权重", weights)):
        require(path.is_file() and not path.is_symlink(), name + "须为已有的本地文件")
    require(not out.exists(), "目标目录已存在，请另开版本")
    frames = _format(audio).frames
    inputs = dict(source=audio, python=python, weights=weights)
    hashes = {k: sha(p) for k, p in inputs.items()}
    out.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix=".inference-", dir=out.resolve()) as scratch:
        work = Path(scratch)
        cache = work / "cache"
        cache.mkdir()
        env = _environment(cache, device)
        cmd = [python.resolve(), "-I", "-B", "-X", "utf8", Path(__file__).resolve(), "--worker",
               audio.resolve(), work, weights.resolve(), device]
        proc = subprocess.run(cmd, env=env, cwd=work, stdin=subprocess.DEVNULL, capture_output=True)
        if proc.returncode:
            detail = proc.stderr.decode("utf8", "replace").strip()[-1200:]
            raise ValueError(f"分轨失败 ({proc.returncode})，检查本地解释器、依赖、权重及设备。{detail}")
        versions = json.loads(proc.stdout)
        require(all(sha(p) == hashes[k] for k, p in inputs.items()), "分轨期间输入改变")
        files = {}
        for name in SOURCES:
            wav = work / (name + ".wav")
            info = _format(wav)
            require(info.frames == frames and info.subtype == "FLOAT", name + " 分轨长度或编码异常")
            files[wav.name] = sha(wav)
        for name in files:
            (work / name).rename(out / name)
    report = dict(model="torchaudio.models.hdemucs_high", device=device, versions=versions,
                  sourceSha256=hashes["source"], pythonSha256=hashes["python"], weightsSha256=hashes["weights"],
                  rate=RATE, channels=2, frames=frames, blockFrames=BLOCK, strideFrames=STRIDE,
                  files=files, heard=False, limitation="分轨仅供辅助听辨，可能有串音或缺失。请对照原混复听。")
    dump(out / "stems.json", report)
    return report


if __name__ == "__main__" and sys.argv[1:2] == ["--worker"]:
    print(json.dumps(_worker(*sys.argv[2:])))
