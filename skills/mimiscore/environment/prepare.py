"""Offline staging and smoke checks. Only setup.ps1 chooses archives and roots."""
import ctypes as ct
import hashlib
import importlib.metadata
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile


def require(condition, message):
    if not condition:
        raise ValueError(message)


def safe_target(root, name):
    path = (root / name).resolve()
    require(path.is_relative_to(root) and ":" not in name, f"Unsafe archive path: {name}")
    return path


def read_cabinet(msi, out):
    """Read a single CAB stream as data. Never invoke an MSI installation."""
    lib = ct.WinDLL("msi")
    handles = []

    def opened(fn, *args):
        handle = ct.c_uint()
        rc = fn(*args, ct.byref(handle))
        if rc:
            raise ct.WinError(rc)
        handles.append(handle)
        return handle

    try:
        db = opened(lib.MsiOpenDatabaseW, str(msi), None)
        query = "SELECT `Data` FROM `_Streams` WHERE `Name`='media1.cab'"
        view = opened(lib.MsiDatabaseOpenViewW, db, query)
        rc = lib.MsiViewExecute(view, 0)
        if rc:
            raise ct.WinError(rc)
        record = opened(lib.MsiViewFetch, view)
        buffer = ct.create_string_buffer(1024 * 1024)
        with out.open("xb") as stream:
            while True:
                size = ct.c_uint(len(buffer))
                rc = lib.MsiRecordReadStream(record, 1, buffer, ct.byref(size))
                if rc:
                    raise ct.WinError(rc)
                if not size.value:
                    break
                stream.write(buffer.raw[:size.value])
    finally:
        for handle in reversed(handles):
            lib.MsiCloseHandle(handle)


def extract_score(msi, dest, tmp):
    # CPython 3.11's _msi is used read-only for the file/directory mapping.
    import _msi
    db = _msi.OpenDatabase(str(msi), _msi.MSIDBOPEN_READONLY)

    def rows(table):
        view = db.OpenView(f"SELECT * FROM `{table}`")
        view.Execute(None)
        while (item := view.Fetch()) is not None:
            yield tuple(item.GetString(i+1) for i in range(item.GetFieldCount()))

    def full_name(entry):
        return entry.split(":")[0].split("|")[-1]

    dirs = {key: (parent, full_name(name)) for key, parent, name in rows("Directory")}
    components = {row[0]: row[2] for row in rows("Component")}
    require(next(rows("Media"))[3] == "#media1.cab", "Unexpected MuseScore media layout")
    with tempfile.TemporaryDirectory(dir=tmp) as folder:
        folder = Path(folder)
        cab = folder / "media.cab"
        read_cabinet(msi, cab)
        subprocess.run([Path(os.environ["SystemRoot"]) / "System32/expand.exe",
                        cab, "-F:*", folder], check=True, stdout=subprocess.DEVNULL,
                       creationflags=subprocess.CREATE_NO_WINDOW)
        for key, component, filename, size, *_ in rows("File"):
            parent = components[component]
            parts = [full_name(filename)]
            while parent != "INSTALL_ROOT":
                parent, label = dirs[parent]
                parts.insert(0, label)
            file = safe_target(folder, key)
            require(file.stat().st_size == int(size), f"Invalid size in MuseScore: {key}")
            target = safe_target(dest, "/".join(parts))
            target.parent.mkdir(parents=True, exist_ok=True)
            file.rename(target)


def extract_tools(root, cache, packages, tmp):
    for pkg in packages:
        kind = pkg["kind"]
        archive = cache / pkg["file"]
        if kind == "wheel":
            # Flat wheels plus the pinned fontTools manual. No hooks or pip.
            with zipfile.ZipFile(archive) as z:
                for item in z.infolist():
                    if item.is_dir():
                        continue
                    if item.filename.split("/")[0].endswith(".data"):
                        manual = f'fonttools-{pkg["version"]}.data/data/share/man/man1/ttx.1'
                        require(pkg["name"] == "fonttools" and item.filename == manual,
                                "Wheel requires a new installation layout")
                        dest = root / "python/share/man/man1/ttx.1"
                    else:
                        dest = safe_target(root / "python/Lib/site-packages", item.filename)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(item) as src, dest.open("xb") as dst:
                        shutil.copyfileobj(src, dst)
        elif kind == "node":
            dest = root / "node"
            dest.mkdir()
            with zipfile.ZipFile(archive) as z:
                for fname in ["node.exe", "LICENSE"]:
                    name = f"node-v{pkg['version']}-win-x64/{fname}"
                    with z.open(name) as src, (dest / fname).open("xb") as dst:
                        shutil.copyfileobj(src, dst)
        elif kind == "alpha":
            module = root / "node_modules/@coderline/alphatab"
            with tarfile.open(archive) as tar:
                for item in tar:
                    if item.isdir():
                        continue
                    require(item.isfile() and item.name.startswith("package/"),
                            "Unexpected alphaTab layout")
                    path = safe_target(module, item.name.removeprefix("package/"))
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with tar.extractfile(item) as src, path.open("xb") as dst:
                        shutil.copyfileobj(src, dst)
        elif kind == "muse":
            extract_score(archive, root / "muse", tmp)


def smoke(root, packages):
    import imageio_ffmpeg
    import mido
    import numpy as np
    from pypdf import PdfReader, PdfWriter
    import pypdfium2 as pdfium
    from fontTools import subset
    import scipy.signal
    import soundfile

    py = root / "python"
    versions = {pkg["name"]: pkg["version"] for pkg in packages}
    require(Path(sys.executable) == py / "python.exe", "Unexpected Python")
    require(sys.version.split()[0] == versions["CPython"].split("+")[0], "Python version mismatch")
    for pkg in packages:
        if pkg["kind"] == "wheel":
            dist = importlib.metadata.distribution(pkg["name"])
            require(dist.version == pkg["version"] and
                    Path(dist.locate_file("")).resolve().is_relative_to(py), pkg["name"])
    wave = io.BytesIO()
    soundfile.write(wave, np.sin(np.arange(128)), 8000, format="WAV")
    wave.seek(0)
    y, sr = soundfile.read(wave)
    require(sr == 8000 and scipy.signal.resample_poly(y, 2, 1).size == 256, "Audio check failed")
    require(mido.Message("note_on", note=60).bytes()[1] == 60, "MIDI check failed")
    data = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=32, height=32)
    writer.write(data)
    require(len(PdfReader(data).pages) == 1 and subset.Subsetter, "PDF writer check failed")
    with pdfium.PdfDocument(data.getvalue()) as doc:
        page = doc[0]
        image = page.render(grayscale=True)
        require(image.width == 32, "PDF renderer check failed")
        image.close()
        page.close()
    exe = Path(imageio_ffmpeg.get_ffmpeg_exe()).resolve()
    require(exe.is_relative_to(py), "Local FFmpeg unavailable")
    subprocess.run([exe, "-version"], check=True, stdout=subprocess.DEVNULL,
                   creationflags=subprocess.CREATE_NO_WINDOW)

    alpha = root / "node_modules/@coderline/alphatab"
    require(json.loads((alpha / "package.json").read_text("utf-8"))["version"]
            == versions["@coderline/alphatab"], "alphaTab version mismatch")
    subprocess.run([root / "node/node.exe", "--no-global-search-paths", "-e",
                    "const a=require(process.argv[1]);"
                    "if(!a.exporter.Gp7Exporter || !a.importer.ScoreLoader || "
                    "process.versions.node!==process.argv[2])process.exit(1)",
                    alpha, versions["Node.js"]], check=True, creationflags=subprocess.CREATE_NO_WINDOW)
    muse = root / "muse/bin/MuseScore4.exe"
    require(muse.is_file(), "Missing MuseScore executable")
    print("OK  CPU / Python / DSP / FFmpeg / MIDI / PDF / Node / alphaTab / MuseScore files")


if __name__ == "__main__":
    mode, home, lock_path, cache_path, temp_path = sys.argv[1:]
    root = Path(home).resolve()
    packages = json.loads(Path(lock_path).read_text("utf-8"))["packages"]
    if mode == "install":
        extract_tools(root, Path(cache_path), packages, Path(temp_path))
    smoke(root, packages)
