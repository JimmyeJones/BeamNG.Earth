"""roadnames.py and earthd's 'where': road names in letters the screen's font lacks (bug 300)."""
import asyncio
import gzip
import json
import os
import sys
import types
import unittest
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import roadnames  # noqa: E402

AR, EN = "شارع المستقبل", "Al Mustaqbal Street"
LAT, LON = 25.198159, 55.269222


def value(names):
    """An MVT string value of a names record, as Overture's tiles hold it."""
    b = json.dumps(names, ensure_ascii=False, separators=(",", ":")).encode()
    n, size = len(b), b""
    while n > 127:
        size += bytes([n & 127 | 128])
        n >>= 7
    return b"\x0a" + size + bytes([n]) + b


TILE = b"\x1a\x05junk" + value({"rules": [{"variant": "common", "value": AR}], "common": {"ar": AR, "en": EN},
                                 "primary": AR}) + b'"\x09' + value({"primary": "Straße"}) + value(
    {"primary": "銀座通り", "common": {"ja-Latn": "Ginza-dōri", "ko": "긴자"}}) + value(
    {"primary": "улица Мира", "common": {"uk": "вулиця Миру"}}) + b'\x0a\x10{"primary":broken'


class Archive:
    def __init__(self, disk=None, net=None):
        self.disk, self.net, self.fetched = disk, net, 0

    def kept(self, key):
        return self.disk

    def tiles(self, keys, kind):
        self.fetched += 1
        self.disk = self.net
        return {keys[0]: self.net}


def names_of(archive):
    return roadnames.RoadNames(types.SimpleNamespace(archive=lambda theme: archive))


class NamesTest(unittest.TestCase):
    def test_latin(self):
        for s in ("", "Main Street", "Rue de l’Église", "Straße 5", "Đường Nguyễn Huệ", "Łódzka"):
            self.assertTrue(roadnames.is_latin(s), s)
        for s in (AR, "52b شارع", "улица", "銀座", "Λεωφόρος", "ถนน", "רחוב"):
            self.assertFalse(roadnames.is_latin(s), s)

    def test_the_names_of_a_tile(self):
        want = {AR: EN, "銀座通り": "Ginza-dōri"}
        self.assertEqual(roadnames.tile_names(TILE), want)
        self.assertEqual(roadnames.tile_names(gzip.compress(TILE)), want)
        self.assertEqual(roadnames.tile_names(b""), {})

    def test_a_tile_not_on_disk_is_asked_for_only_then(self):
        a = Archive(net=TILE)
        rn = names_of(a)
        self.assertIsNone(rn.cell((14, 1, 2)))
        self.assertEqual(a.fetched, 0)
        self.assertEqual(rn.cell((14, 1, 2), fetch=True)[AR], EN)
        self.assertEqual(rn.cell((14, 1, 2))[AR], EN)
        self.assertEqual(roadnames.RoadNames(None).cell((14, 1, 2)), {})


class WhereTest(unittest.TestCase):
    def where(self, archive, name=AR, number=""):
        import earthd
        import geocode
        sent, tasks = [], []

        async def run():
            pool = ThreadPoolExecutor(1)
            surface = types.SimpleNamespace(roads=lambda la, lo: ([], True), road_routes=lambda la, lo: {})
            rn = names_of(archive)
            s = types.SimpleNamespace(surface=surface, ui_pool=pool, place_pool=pool, road_names=lambda: rn)
            conn = types.SimpleNamespace(s=s, send=sent.append,
                                         spawn=lambda c: tasks.append(asyncio.ensure_future(c)))
            conn._street_latin = lambda *a: earthd.Connection._street_latin(conn, *a)
            conn._where_latin_later = lambda *a: earthd.Connection._where_latin_later(conn, *a)
            await earthd.Connection.where(conn, {"id": 7, "lat": LAT, "lon": LON})
            for t in tasks:
                await t
            pool.shutdown()
        real = geocode.nearest_street
        geocode.nearest_street = lambda *a, with_number=False, **k: (name, number) if with_number else name
        try:
            asyncio.run(run())
        finally:
            geocode.nearest_street = real
        return sent

    def test_the_english_name_goes_with_the_local_one(self):
        base = {"type": "where_result", "id": 7, "street": AR}
        self.assertEqual(self.where(Archive(disk=TILE)), [dict(base, streetLatin=EN)])
        self.assertEqual(self.where(Archive(net=TILE)), [base, dict(base, streetLatin=EN)], "the tile not on disk")

    def test_without_one_the_number(self):
        self.assertEqual(self.where(Archive(disk=b""), number="E 11")[0]["streetLatin"], "E 11")
        self.assertNotIn("streetLatin", self.where(Archive(disk=b""))[0])

    def test_latin_names_stay_as_they_were(self):
        a = Archive(net=TILE)
        self.assertEqual(self.where(a, name="Königstraße"), [{"type": "where_result", "id": 7, "street": "Königstraße"}])
        self.assertEqual(a.fetched, 0)


if __name__ == "__main__":
    unittest.main()
