"""Decode the GPIF tree with the same offline standard library as MusicXML.

Nodes sent to the bundled Node process are [tag, attributes, text, children].
Only direct children are compared. No filesystem, URL or DTD lookup.
"""
import json
import sys
from xml.etree import ElementTree as ET


class GPIFTree(ET.TreeBuilder):
    def __init__(self):
        super().__init__()
        self.depth = self.count = 0

    def start(self, tag, attrs):
        self.depth += 1
        self.count += 1
        if self.depth > 80 or self.count > 2_000_000:
            raise ValueError("GPIF XML exceeds structure limit")
        if "{" in tag or any("{" in key for key in attrs):
            raise ValueError("unsupported namespace in GPIF XML")
        return super().start(tag, attrs)

    def end(self, tag):
        self.depth -= 1
        return super().end(tag)

    def doctype(self, *_):
        raise ValueError("GPIF DTD is not permitted")


def node(e):
    if len(e) and ((e.text or "").strip() or any((c.tail or "").strip() for c in e)):
        raise ValueError(f"unexpected mixed content in GPIF {e.tag}")
    return [e.tag, e.attrib, (e.text or "").strip(), list(e)]


if __name__ == "__main__":
    try:
        parser = ET.XMLParser(target=GPIFTree(), encoding="UTF-8")
        root = ET.parse(sys.stdin.buffer, parser=parser).getroot()
        if root.tag != "GPIF":
            raise ValueError("missing GPIF root")
        print(json.dumps(root, ensure_ascii=False, separators=(",", ":"), default=node))
    except (ET.ParseError, ValueError, LookupError) as error:
        sys.exit(str(error))
