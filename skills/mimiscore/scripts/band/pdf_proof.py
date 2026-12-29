"""Proof the vector paths and text of the pinned MuseScore Qt exporter.

Only consume the layout engine's own PDFs. PDFium renders the actual ink.
The narrow operator reader below handles Qt's horizontal Identity-H labels
and paths. It is not a parser for third-party or arbitrary PDF layouts.
"""
from collections import namedtuple
from io import BytesIO
from math import hypot
import re

from pypdf import PdfWriter
from pypdf._cmap import get_encoding
from pypdf.generic import DecodedStreamObject, NameObject, RectangleObject
import pypdfium2 as pdfium

Point = namedtuple("Point", "x y")


class Rect(namedtuple("Bounds", "x0 y0 x1 y1")):
    __slots__ = ()

    @property
    def width(self):
        return self.x1 - self.x0

    @property
    def height(self):
        return self.y1 - self.y0


def _rect(points):
    x, y = zip(*points)
    return Rect(min(x), min(y), max(x), max(y))


def _multiply(t, u):
    a,b,c,d,e,f = t
    g,h,i,j,k,l = u
    return (a*g+c*h, b*g+d*h, a*i+c*j, b*i+d*j, a*k+c*l+e, b*k+d*l+f)


def _font_data(ref):
    font = ref.get_object()
    if font.get("/Encoding") != "/Identity-H":
        raise ValueError("制版字体编码不符")
    desc = font["/DescendantFonts"][0].get_object()
    face = desc["/FontDescriptor"]
    widths = {}
    it = iter(desc["/W"] if "/W" in desc else ())
    for start in it:
        block = next(it)
        if isinstance(block, list):
            widths.update(enumerate(block, start))
        else:
            widths.update(dict.fromkeys(range(start, block+1), next(it)))
    asc = float(face["/Ascent"])
    return (str(font["/BaseFont"]).split("+")[-1].lstrip("/"), get_encoding(font)[1],
            widths, float(desc.get("/DW", 1000)), asc / (asc - float(face["/Descent"])))


def _pixels(page, scale, stream=None, a4=False):
    """Render a single page without mutating the source PDF or its media box."""
    writer = PdfWriter()
    copy = writer.add_page(page)
    if a4:
        copy.mediabox = RectangleObject((0, 0, 210 * 72/25.4, 297 * 72/25.4))
        copy.pop("/CropBox", None)
    if stream is not None:
        obj = DecodedStreamObject()
        obj.set_data(stream)
        copy[NameObject("/Contents")] = writer._add_object(obj)
        copy.pop("/Annots", None)
    buf = BytesIO()
    writer.write(buf)
    doc = pdfium.PdfDocument(buf.getvalue())
    try:
        sheet = doc[0]
        bitmap = sheet.render(scale=scale, grayscale=True, draw_annots=True)
        try:
            return bitmap.to_numpy().reshape(bitmap.height, bitmap.width).copy()
        finally:
            bitmap.close()
    finally:
        doc.close()


class Page:
    def __init__(self, page, number):
        self.page = page
        self.number = number
        box = page.mediabox
        if (page.rotation or page.user_unit != 1 or box.left or box.bottom
                or tuple(page.cropbox) != tuple(box)):
            raise ValueError("制版页方向或裁切框不符")
        self.rect = Rect(0., 0., float(box.width), float(box.height))
        self.paths, self.spans = [], []
        self._read()

    def get_drawings(self):
        return self.paths

    def get_texttrace(self):
        return self.spans

    def pixels(self, scale):
        return _pixels(self.page, scale)

    def _read(self):
        resources = self.page["/Resources"]
        fonts = {}
        state = []
        identity = (1., 0., 0., 1., 0., 0.)
        matrix, width, opacity, mode = identity, 1., 1., 0
        path = []
        pen = None
        chars = []
        key = None

        def point(x, y):
            a,b,c,d,e,f = matrix
            return Point(a*x+c*y+e, self.rect.height-(b*x+d*y+f))

        contents = self.page.get_contents()
        if contents is None:
            return
        for args, op in contents.operations:
            if op == b"q":
                state.append((matrix, width, opacity, mode))
            elif op == b"Q":
                matrix, width, opacity, mode = state.pop()
            elif op == b"cm":
                matrix = _multiply(matrix, map(float, args))
            elif op == b"w":
                width = float(args[0])
            elif op == b"gs":
                opacity = float(resources["/ExtGState"][args[0]].get("/ca", opacity))
            elif op == b"m":
                pen = point(*map(float, args))
            elif op in (b"l", b"c"):
                points = [point(float(args[i]), float(args[i+1])) for i in range(0, len(args), 2)]
                path.append((op.decode(), pen, *points))
                pen = points[-1]
            elif op in (b"S", b"s", b"B", b"B*", b"b", b"b*", b"f", b"f*", b"n"):
                if path and op != b"n":
                    kind = "s" if op in (b"S", b"s") else ("f" if op.startswith(b"f") else "fs")
                    self.paths.append(dict(type=kind, items=path, width=width*hypot(*matrix[:2]),
                                           rect=_rect(p for item in path for p in item[1:])))
                path, pen = [], None
            elif op == b"BT":
                line = text = identity
                chars, key = [], None
            elif op == b"Tr":
                mode = int(args[0])
            elif op == b"Tf":
                key, size = str(args[0]), float(args[1])
                # Skip our title and page numbers. They use separate /Mimi fonts.
                if not re.fullmatch(r"/F[0-9]+", key):
                    key = None
                elif key not in fonts:
                    fonts[key] = _font_data(resources["/Font"][key])
            elif op == b"Tm":
                line = text = tuple(map(float, args))
            elif op == b"Td":
                line = text = _multiply(line, (1, 0, 0, 1, *map(float, args)))
            elif op == b"Tj" and key:
                font, cmap, widths, default, ascent = fonts[key]
                data = args[0].original_bytes
                for i in range(0, len(data), 2):
                    gid = int.from_bytes(data[i:i+2], "big")
                    a,b,c,d,x,y = _multiply(matrix, text)
                    if abs(b)+abs(c) > 1e-6 or a <= 0 or d <= 0 or (
                            (font == "FreeSans" or "Italic" in font) and abs(a-d) > 1e-6):
                        raise ValueError("制版文字方向不符")
                    y = self.rect.height - y
                    height = size * d
                    advance = float(widths.get(gid, default)) * size / 1000
                    top = y - height*ascent
                    box = Rect(x, top, x+a*advance, top+height)
                    # Qt maps its shared blank glyph to U+0009 in these embedded fonts.
                    char = cmap.get(chr(gid), "\ufffd")[0]
                    chars.append((ord(" " if char == "\t" else char), gid, (x, y), box))
                    text = _multiply(text, (1, 0, 0, 1, advance, 0))
            elif op == b"ET" and chars:
                bbox = _rect(point for *_, r in chars for point in (r[:2], r[2:]))
                self.spans.append(dict(font=font, key=key, size=height, bbox=bbox, chars=chars,
                                       opacity=opacity, type=mode, dir=(1., 0.)))
                chars = []


def text_mask(page, scale, spans, where):
    """Redraw the same digits and gestures in black, without other graphics."""
    commands = []
    for span in spans:
        key = span["key"]
        if not re.fullmatch(r"/F[0-9]+", key) or span["dir"] != (1., 0.):
            raise ValueError(f"{where} · TAB 字体或方向与制版环境不符")
        for _, gid, (x, y), _ in span["chars"]:
            commands.append(f'BT {key} {span["size"]:.6f} Tf 1 0 0 1 {x:.6f} '
                            f'{page.rect.height-y:.6f} Tm <{gid:04X}> Tj ET\n')
    return _pixels(page.page, scale, "".join(commands).encode("ascii"))


def original_pixels(raw, scale):
    return _pixels(raw, scale, a4=True)
