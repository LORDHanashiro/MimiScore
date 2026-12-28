"""Optional single public video via a user-selected local yt-dlp.exe."""
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import parse_qs, urlsplit

from .model import dump, require, sha


def _source(url):
    require(len(url) <= 4096 and not any(c.isspace() or not c.isprintable() for c in url),
            "请提供普通 HTTPS 视频链接")
    try:
        parts = urlsplit(url)
        query = parse_qs(parts.query, keep_blank_values=True, max_num_fields=64)
    except ValueError:
        raise ValueError("视频地址无效") from None
    require(parts.scheme == "https", "只支持 HTTPS 视频页")
    host = parts.netloc.lower()
    if host in ("bilibili.com", "www.bilibili.com"):
        match = re.fullmatch(r"/video/(BV[A-Za-z0-9]{10})/?", parts.path)
        require(match and "p" not in query, "仅支持普通单视频 BV 链接，不接受分 P 参数")
        key = match[1]
        return "BiliBili", key, f"https://www.bilibili.com/video/{key}/"
    if host == "youtu.be":
        require("v" not in query and parts.path.startswith("/"), "视频编号不明确")
        key = parts.path[1:]
    else:
        require(host in ("youtube.com", "www.youtube.com", "music.youtube.com", "m.youtube.com")
                and parts.path == "/watch" and len(query.get("v", [])) == 1,
                "请提供 YouTube watch 视频页、youtu.be 短链接或普通单视频 BV 链接")
        key = query["v"][0]
    require(re.fullmatch(r"[A-Za-z0-9_-]{11}", key), "YouTube 视频编号无效")
    return "Youtube", key, f"https://www.youtube.com/watch?v={key}"


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _metadata(text):
    # Keep only short, printable public labels. Do not copy URLs or query strings.
    return " ".join(s for s in str(text or "").split() if s.isprintable()
                    and not any(c in s for c in ("://", "?", "=")))[:180]


def fetch(url: str, out: Path, tool: Path) -> dict:
    """Download one direct audio stream into a new directory, with local provenance."""
    site, key, canonical = _source(url)
    tool, out = Path(tool), Path(out)
    require(tool.is_absolute() and tool.name.lower() == "yt-dlp.exe"
            and not str(tool).startswith(("//", "\\\\")) and not tool.is_symlink()
            and tool.is_file() and not str(tool.resolve()).startswith(("//", "\\\\")),
            "请指定已核实可信的本机 yt-dlp.exe 绝对路径")
    require(not out.exists(), "取源目录已存在，请另取新目录")
    out = out.resolve()
    source = dict(url=canonical, site=site, video_id=key, started_utc=_now(),
                  tool_sha256=sha(tool))
    out.mkdir(parents=True, exist_ok=False)
    dump(out / "source.json", source)
    tmp = out / "tmp"
    tmp.mkdir()
    env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR") if k in os.environ}
    env.update({k: str(tmp) for k in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
                                      "TEMP", "TMP", "TMPDIR")})
    env.update(YTDLP_NO_PLUGINS="1", PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1")
    match = f"id = {key} & !is_live"
    match += " & availability = public" if site == "Youtube" else " & availability =? public"
    args = [
        str(tool), "--ignore-config", "--no-plugin-dirs", "--no-js-runtimes",
        "--no-remote-components", "--no-update", "--no-cache-dir", "--no-cookies",
        "--no-cookies-from-browser", "--no-exec", "--no-mark-watched",
        "--use-extractors", site, "--match-filters", match, "--no-playlist",
        "--playlist-items", "1", "--no-overwrites", "--no-continue", "--fixup", "never",
        "--abort-on-error", "--abort-on-unavailable-fragments", "--no-progress",
        "--socket-timeout", "20", "--retries", "2", "--max-filesize", "256M",
        "--downloader", "native", "--format", "bestaudio[protocol=https]",
        "--output", "source.%(ext)s", "--encoding", "utf-8", "--no-simulate",
        "--print", "after_move:%(.{id,title,uploader,duration,availability,ext})j",
        "--", canonical,
    ]

    def fail(reason, code=None):
        dump(out / "result.json", dict(source, status="failed", finished_utc=_now(),
                                       reason=reason, returncode=code))
        raise ValueError(reason)

    try:
        proc = subprocess.run(args, cwd=out, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=600)
    except subprocess.TimeoutExpired:
        fail("单视频取源超时，请保留失败现场并核对可访问性")
    except OSError:
        fail("无法启动指定工具，请核对本机可信 yt-dlp.exe")
    if proc.returncode:
        fail("取源失败，请核对工具版本、网络和公开可访问性，或改用本地音频", proc.returncode)
    try:
        info = json.loads(proc.stdout)
    except (ValueError, RecursionError):
        fail("未取得唯一的单视频回执，请核对是否为可直接访问的公开音频")
    if not isinstance(info, dict) or info.get("id") != key:
        fail("单视频回执与指定视频编号不符")
    if info.get("availability") != "public" and not (
            site == "BiliBili" and info.get("availability") is None):
        fail("未确认公开视频，停止取源")
    ext = info.get("ext")
    if ext not in ("webm", "m4a", "mp4", "opus", "ogg", "aac", "mp3", "flac", "wav"):
        fail("没有取得支持的音频格式")
    audio = out / f"source.{ext}"
    if (audio.is_symlink() or not audio.is_file() or audio.resolve().parent != out or
            not 0 < audio.stat().st_size <= 256 * 1024 * 1024):
        fail("音频缺失、为空或超过 256 MiB")
    seconds = info.get("duration")
    if type(seconds) not in (int, float) or not 0 < seconds < math.inf:
        seconds = None
    result = dict(source, status="downloaded", finished_utc=_now(), audio=audio.name,
                  sha256=sha(audio), bytes=audio.stat().st_size, duration_seconds=seconds,
                  title=_metadata(info.get("title")), uploader=_metadata(info.get("uploader")),
                  availability=info.get("availability"), version_review="待人工核对录音版本与使用条件")
    dump(out / "result.json", result)
    return result
