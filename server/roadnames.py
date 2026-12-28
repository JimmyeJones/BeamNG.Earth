"""The English or Latin names of roads whose local name is in other letters (bug 300, 2026-12-28: the status bar's font has
no Arabic, "Al Mustaqbal Street" in Dubai was a row of replacement marks). The map cells' roads keep Overture's primary
name only; its translations (names.common: OpenStreetMap's name:en, name:ja-Latn ...) are in the vector tile the cell
was read from, kept on disk (pmtiles.py). Read from there when a name needs one, for the screen's labels alone: the
cells, the facts and the plans are as they were. The mod chooses by its font (roadname.lua)."""
import gzip
import json
import re
import threading
from collections import OrderedDict

CELLS = 64          # cells' names kept
LATIN_END = 0x250   # the Latin blocks' end; past them only ...
LATIN_MORE = ((0x300, 0x370), (0x1E00, 0x1F00), (0x2010, 0x2070))   # ... accents, Vietnamese and punctuation are Latin

# a string value of an MVT layer that starts as Overture's names record: its tag, its length (a varint), the JSON
_NAMES = re.compile(rb'\x0a([\x80-\xff]{0,3}[\x00-\x7f])(?=\{"(?:rules|common|primary)":)')


def is_latin(text):
    """Whether every character of text is in the Latin blocks (digits, punctuation and accents too). Pure."""
    return all(ord(c) < LATIN_END or any(a <= ord(c) < b for a, b in LATIN_MORE) for c in text)


def latin_of(common):
    """The name to show of a names.common ({language: name}): the English one, else a romanised one (ja-Latn), else the
    first other language's in Latin letters, else None. Pure."""
    if not isinstance(common, dict):
        return None
    for lang in sorted(common, key=lambda k: (k != "en", not k.lower().endswith("-latn"), k)):
        name = common[lang]
        if isinstance(name, str) and name.strip() and is_latin(name):
            return " ".join(name.split())
    return None


def tile_names(tile):
    """{local name: Latin name} of the names not in Latin letters of a vector tile (as stored: gzip or plain). Pure."""
    if tile[:2] == b"\x1f\x8b":
        tile = gzip.decompress(tile)
    out = {}
    for m in _NAMES.finditer(tile):
        n = sum((b & 127) << (7 * k) for k, b in enumerate(m.group(1)))
        try:
            names = json.loads(tile[m.end():m.end() + n])
        except ValueError:          # (bytes that only look like one)
            continue
        local = names.get("primary")
        if isinstance(local, str) and local not in out and not is_latin(local):
            latin = latin_of(names.get("common"))
            if latin:
                out[local] = latin
    return out


class RoadNames:
    """The Latin road names per map cell from the cells' own vector tiles. reader: pmtiles.Reader, or None (another map
    source: no names)."""

    def __init__(self, reader):
        self.reader = reader
        self._lock = threading.Lock()
        self._cells = OrderedDict()

    def cell(self, key, fetch=False):
        """{local name: Latin name} of map cell key, or None when its tile is not on disk; fetch: read it then, as a
        background job (raises as pmtiles does)."""
        key = tuple(key)
        with self._lock:
            got = self._cells.get(key)
            if got is not None:
                self._cells.move_to_end(key)
                return got
        if self.reader is None:
            return {}
        archive = self.reader.archive("transportation")
        tile = archive.tiles([key], "background")[key] if fetch else archive.kept(key)
        if tile is None:
            return None
        got = tile_names(tile)
        with self._lock:
            self._cells[key] = got
            while len(self._cells) > CELLS:
                self._cells.popitem(last=False)
        return got
