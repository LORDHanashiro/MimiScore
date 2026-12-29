"""Add page furniture and bookmarks to MuseScore PDFs without re-encoding the score."""

from hashlib import sha256
from io import BytesIO
from itertools import groupby
import os
from pathlib import Path
import re
from struct import pack

from fontTools import subset
from fontTools.ttLib import TTFont
from pypdf import PdfWriter
from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject,
                           NameObject, NumberObject, RectangleObject, TextStringObject)


MM = 72 / 25.4
WIDTH, HEIGHT = 210 * MM, 297 * MM
_WINDOWS = Path(os.environ["WINDIR"]) / "Fonts"
_LATIN = (_WINDOWS / "times.ttf", _WINDOWS / "arial.ttf",
          Path("/usr/share/fonts/truetype/liberation2/LiberationSerif-Regular.ttf"),
          Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"),
          Path("/System/Library/Fonts/Supplemental/Times New Roman.ttf"))
_HAN = (_WINDOWS / "msyh.ttc", _WINDOWS / "simsun.ttc", _WINDOWS / "simhei.ttf",
        _WINDOWS / "meiryo.ttc", _WINDOWS / "simsunb.ttf", _WINDOWS / "SimsunExtG.ttf",
        _WINDOWS / "seguisym.ttf", Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"),
        Path("/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf"),
        Path("/System/Library/Fonts/STHeiti Light.ttc"))


def _dictionary(**items):
    return DictionaryObject({NameObject("/" + k): v for k, v in items.items()})


def _stream(writer, data, font=False):
    stream = DecodedStreamObject()
    stream.set_data(data)
    encoded = stream.flate_encode()
    if font:
        encoded[NameObject("/Length1")] = NumberObject(len(data))
    return writer._add_object(encoded)


def _unicode_map(chars):
    """Map two-byte character IDs to UTF-16BE, including supplementary characters."""
    lines = ["/CIDInit /ProcSet findresource begin", "12 dict begin", "begincmap",
             "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
             "/CMapName /Adobe-Identity-UCS def", "/CMapType 2 def",
             "1 begincodespacerange", "<0000> <FFFF>", "endcodespacerange"]
    for start in range(0, len(chars), 100):
        block = chars[start:start+100]
        lines.append(f"{len(block)} beginbfchar")
        for cid, char in enumerate(block, start+1):
            lines.append(f"<{cid:04X}> <{char.encode('utf-16-be').hex()}>")
        lines.append("endbfchar")
    lines.extend(["endcmap", "CMapName currentdict /CMap defineresource pop", "end", "end"])
    return "\n".join(lines).encode("ascii")


def _embed(writer, face, chars):
    """Build a Type 0 font with explicit character-to-glyph and Unicode mappings."""
    if len(chars) > 65535:
        raise ValueError("Too many distinct characters in one PDF header font")
    options = subset.Options(layout_features=[], ignore_missing_unicodes=False)
    options.drop_tables += ["FFTM", "GDEF", "GSUB", "GPOS", "BASE", "MATH", "meta", "MERG"]
    sub = subset.Subsetter(options=options)
    sub.populate(text="".join(chars))
    sub.subset(face)
    buf = BytesIO()
    face.save(buf)
    data = buf.getvalue()
    tag = "".join(chr(65 + b % 26) for b in sha256(data).digest()[:6])
    ps_name = face["name"].getDebugName(6) or "MimiScore"
    name = NameObject("/" + tag + "+" + re.sub("[^a-zA-Z0-9.-]", "", ps_name))
    head = face["head"]

    def units(value):
        return NumberObject(round(value * 1000 / head.unitsPerEm))

    box = ArrayObject(units(v) for v in (head.xMin, head.yMin, head.xMax, head.yMax))
    ascent = face["hhea"].ascent
    descriptor = _dictionary(
        Type=NameObject("/FontDescriptor"), FontName=name, Flags=NumberObject(4), FontBBox=box,
        ItalicAngle=FloatObject(face["post"].italicAngle), StemV=NumberObject(80),
        Ascent=units(ascent), Descent=units(face["hhea"].descent),
        CapHeight=units(getattr(face["OS/2"], "sCapHeight", 0) or ascent),
        FontFile2=_stream(writer, data, font=True))

    # Subsetting renumbers glyphs. Different characters can also share a glyph.
    cmap = face.getBestCmap()
    gids = bytearray(b"\0\0")
    widths = ArrayObject()
    for char in chars:
        glyph = cmap[ord(char)]
        gids.extend(pack(">H", face.getGlyphID(glyph)))
        widths.append(units(face["hmtx"][glyph][0]))
    system = _dictionary(Registry=TextStringObject("Adobe"), Ordering=TextStringObject("Identity"),
                         Supplement=NumberObject(0))
    descendant = _dictionary(
        Type=NameObject("/Font"), Subtype=NameObject("/CIDFontType2"), BaseFont=name,
        CIDSystemInfo=system, FontDescriptor=writer._add_object(descriptor),
        CIDToGIDMap=_stream(writer, bytes(gids)), W=ArrayObject([NumberObject(1), widths]))
    font = _dictionary(
        Type=NameObject("/Font"), Subtype=NameObject("/Type0"), BaseFont=name,
        Encoding=NameObject("/Identity-H"), DescendantFonts=ArrayObject([writer._add_object(descendant)]),
        ToUnicode=_stream(writer, _unicode_map(chars)))
    return writer._add_object(font), widths


def _fonts(writer, text, paths):
    """Use installed, static TrueType faces licensed for editable subset embedding."""
    missing = set(text)
    lookup = {}
    for path in paths:
        if not missing:
            break
        if not path.is_file():
            continue
        with TTFont(path, fontNumber=0, lazy=True, recalcTimestamp=False) as face:
            # Only installable (0) and editable (8). Exclude preview-only,
            # restricted, no-subsetting and bitmap-only faces.
            if ("glyf" not in face or "fvar" in face or "OS/2" not in face
                    or face["OS/2"].fsType not in (0, 8)):
                continue
            cmap = face.getBestCmap() or {}
            chars = sorted(c for c in missing if ord(c) in cmap and face.getGlyphID(cmap[ord(c)]))
            if chars:
                font, widths = _embed(writer, face, chars)
                for cid, (char, width) in enumerate(zip(chars, widths), 1):
                    lookup[char] = (font, cid, width)
                missing.difference_update(chars)
    if missing:
        codes = ", ".join(f"U+{ord(c):04X}" for c in sorted(missing))
        raise ValueError(f"No embeddable TrueType glyph for {codes}. "
                         "Check the installed Latin and Chinese system fonts.")
    return lookup


def _overlay(writer, page, lines, fonts):
    # Pages can share resources and content arrays. Give this page its own
    # containers and leave all original stream objects and resource names intact.
    resources = DictionaryObject(page.get("/Resources", DictionaryObject()).get_object())
    names = DictionaryObject(resources.get("/Font", DictionaryObject()).get_object())
    resources[NameObject("/Font")] = names
    page[NameObject("/Resources")] = resources
    used = {}
    commands = ["Q", "q", "0 g"]
    for text, x, y, size, anchor, limit in lines:
        glyphs = [fonts[text.isascii()][c] for c in text]
        width = sum(g[2] for g in glyphs) / 1000
        size = min(size, limit / max(width, 1))
        x -= width * size * anchor
        commands.append(f"BT 1 0 0 1 {x:.5f} {HEIGHT-y:.5f} Tm")
        for font, run in groupby(glyphs, key=lambda g: g[0]):
            if font not in used:
                key = NameObject(f"/Mimi{font.idnum}")
                while key in names:
                    key = NameObject(key + "_")
                used[font] = key
                names[key] = font
            # All user text is represented as hexadecimal CIDs.
            data = "".join(f"{g[1]:04X}" for g in run)
            commands.append(f"{used[font]} {size:.5f} Tf <{data}> Tj")
        commands.append("ET")
    commands.append("Q")
    # Bracket the entire original score so its transforms and clip cannot
    # affect the added text. Do not parse or rewrite its graphics operators.
    contents = ArrayObject([_stream(writer, b"q\n")])
    if "/Contents" in page:
        original = page["/Contents"]
        contents.extend(original if isinstance(original, ArrayObject) else [page.raw_get("/Contents")])
    contents.append(_stream(writer, ("\n" + "\n".join(commands) + "\n").encode("ascii")))
    page[NameObject("/Contents")] = contents


def publish(src, dest, doc, tr, pages):
    """Publish the full score or one part, using the one-based page map for bookmarks."""
    writer = PdfWriter(clone_from=src)
    if not pages or len(writer.pages) != pages[-1]:
        raise ValueError(f"{Path(dest).name} · 乐谱页码与实页不符")
    for page in writer.pages:
        box = page.cropbox
        if (page.rotation or page.user_unit != 1 or abs(float(box.width) / MM - 210) > .4
                or abs(float(box.height) / MM - 297) > .4):
            raise ValueError(f"{Path(dest).name} · 页面不是 A4")
        page.mediabox = RectangleObject((0, 0, WIDTH, HEIGHT))
        page.pop("/CropBox", None)

    # Positions are measured from the top edge. Anchor is the fraction of
    # the measured line width to the left of the requested x coordinate.
    credit = " · ".join(filter(None, [doc.get("artist"), doc["edition"]]))
    header = [(doc["title"], WIDTH/2, 56, 22, .5, 495),
              (credit, 194*MM, 75, 10, 1, 360),
              ("扒谱 " + doc["transcriber"], 194*MM, 90, 10, 1, 360)]
    if tr:
        header.append((tr["name"], 16*MM, 90, 12, 0, 125))
    header = [(" ".join(text.split()), *args) for text, *args in header if text.strip()]
    footers = [(str(i+1), WIDTH/2, 286*MM, 10, .5, 495) for i in range(len(writer.pages))]
    fonts = {}
    for ascii_only, paths in [(True, _LATIN + _HAN), (False, _HAN + _LATIN)]:
        text = "".join(t for t, *_ in header + footers if t.isascii() == ascii_only)
        fonts[ascii_only] = _fonts(writer, text, paths)
    for i, page in enumerate(writer.pages):
        _overlay(writer, page, (header if i == 0 else []) + [footers[i]], fonts)

    writer.root_object.pop("/Outlines", None)
    toc = [(str(b["label"]), pages[i]) for i, b in enumerate(doc["bars"]) if b.get("label")]
    for label, number in toc or [(doc["title"], 1)]:
        writer.add_outline_item(title=label, page_number=number-1)
    writer.add_metadata({"/Title": doc["title"], "/Author": doc["transcriber"],
                         "/Subject": doc["edition"]})
    writer.write(dest)
