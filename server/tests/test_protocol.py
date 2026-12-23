import asyncio
import json
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import protocol  # noqa: E402


class FramingTest(unittest.TestCase):
    def test_encode_layout(self):
        b = protocol.encode({"type": "hello", "protocol": 1, "s": "é"})
        n = struct.unpack("<I", b[:4])[0]
        self.assertEqual(n, len(b) - 4)
        self.assertEqual(b[4:].decode("utf-8"), '{"type":"hello","protocol":1,"s":"é"}')   # UTF-8: the game's jsonDecode keeps \\u escapes as text

    def test_decoder_split_and_batched(self):
        msgs = [{"type": "pose", "x": i * 1.5} for i in range(5)]
        data = b"".join(protocol.encode(m) for m in msgs)
        d = protocol.Decoder()
        out = []
        for i in range(len(data)):          # one byte at a time
            out += d.feed(data[i:i + 1])
        self.assertEqual(out, msgs)
        self.assertEqual(protocol.Decoder().feed(data), msgs)

    def test_bad_frames(self):
        with self.assertRaises(protocol.ProtocolError):
            protocol.Decoder().feed(struct.pack("<I", 3) + b"{x}")
        with self.assertRaises(protocol.ProtocolError):
            protocol.Decoder().feed(struct.pack("<I", 2) + b"[]")
        with self.assertRaises(protocol.ProtocolError):
            protocol.Decoder().feed(struct.pack("<I", protocol.MAX_FRAME + 1))

    def test_async_reader(self):
        async def run():
            r = asyncio.StreamReader()
            r.feed_data(protocol.encode({"type": "a"}) + protocol.encode({"type": "b"}))
            r.feed_eof()
            return [await protocol.read_message(r) for _ in range(3)]
        self.assertEqual(asyncio.run(run()), [{"type": "a"}, {"type": "b"}, None])

    def test_raw_json_spliced_as_is(self):
        """A RawJson value (a tile file read in its worker) goes into the frame as its text; the frame decodes to the
        same message as with the parsed value."""
        text = '{"groups":["a"],"items":[[1,2.5,-0.125]],"name":"Côte"}'
        msg = {"type": "veg_tile", "key": "g17_1_2", "data": protocol.RawJson(text), "slots": {"shape": ["p", 3]}}
        frame = protocol.encode(msg)
        self.assertIn(text.encode("utf-8"), frame)
        want = {"type": "veg_tile", "key": "g17_1_2", "data": json.loads(text), "slots": {"shape": ["p", 3]}}
        self.assertEqual(protocol.decode_payload(frame[4:]), want)
        self.assertEqual(protocol.HEADER.unpack(frame[:4])[0], len(frame) - 4)
        self.assertEqual(msg["data"]["items"], [[1, 2.5, -0.125]], "read as the value it holds")
        self.assertEqual(json.loads(protocol.encode({"d": protocol.RawJson("[1]")})[4:]), {"d": [1]}, "no other key")

    def test_waiting_poses_merged(self):
        """Poses that came while the loop stood are one pose: the later one, slotsGone joined (as the Rust host's
        merge.rs); none across another message or another anchor, and a half-arrived frame stays."""
        P = lambda n, aid=1, **kw: {"type": "pose", "anchorId": aid, "x": n, **kw}
        msgs = [P(1, slotsGone=["a"]), P(2, slotsGone={}), P(3, slotsGone=["b", "c"]), P(4), {"type": "commit"},
                P(5), P(6, aid=2), P(7, aid=2), P(8, aid=2, slotsGone="?"), P(9, aid=2)]
        tail = protocol.encode(P(10, aid=2))

        async def run():
            r, out = asyncio.StreamReader(), []
            r.feed_data(b"".join(map(protocol.encode, msgs)) + tail[:20])
            for _ in range(6):
                out.append(protocol.latest_pose(r, await protocol.read_message(r)))
            r.feed_data(tail[20:])
            r.feed_eof()
            out.append(protocol.latest_pose(r, await protocol.read_message(r)))
            return out, await protocol.read_message(r)
        out, end = asyncio.run(run())
        self.assertEqual(out, [P(4, slotsGone=["a", "b", "c"]), {"type": "commit"}, P(5), P(7, aid=2), msgs[8], P(9, aid=2),
                               P(10, aid=2)])
        self.assertIsNone(end)

    def test_pose_merge_resumes_the_socket(self):
        class Transport:
            paused = False

            def pause_reading(self):
                self.paused = True

            def resume_reading(self):
                self.paused = False

        async def run():
            r, t = asyncio.StreamReader(limit=1024), Transport()
            r.set_transport(t)
            r.feed_data(b"".join(protocol.encode({"type": "pose", "anchorId": 1, "x": i}) for i in range(200)))
            self.assertTrue(t.paused)
            m = protocol.latest_pose(r, await protocol.read_message(r))
            self.assertFalse(t.paused, "read on: the game's queue drains")
            return m
        self.assertEqual(asyncio.run(run())["x"], 199)

    def test_async_reader_truncated(self):
        async def run():
            r = asyncio.StreamReader()
            r.feed_data(protocol.encode({"type": "a"})[:-2])
            r.feed_eof()
            return await protocol.read_message(r)
        with self.assertRaises(protocol.ProtocolError):
            asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
