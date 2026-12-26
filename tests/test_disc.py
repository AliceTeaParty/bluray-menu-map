"""Synthetic byte-level fixtures only. Run with python -m unittest discover -s tests."""

from pathlib import Path
from struct import pack
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from bluray import Reader, follow, ig_routes, playlist
from graphics import bitmap, inspect_ig, segments
from inspect_disc import inspect
from overview import overview, timeline


def block(data, n=2):
    return len(data).to_bytes(n, "big") + data


def streams(*entries):
    header = bytes(5) + bytes([len(entries)]) + bytes(8)
    return block(header + b"".join(block(x, 1) + b"\x01\x91" for x in entries))


def playitem(clip, start, end, angle=None, ig=None):
    data = clip + b"M2TS" + pack(">HBII", 16 if angle else 0, 0, start, end) + bytes(12)
    if angle:
        data += b"\x02\x00" + angle + b"M2TS\x00"
    return block(data + (ig or streams()))


def make_pl(items, marks=(), mode=1):
    body = block(pack(">HHH", 0, len(items), 0) + b"".join(items), 4)
    entries = b"".join(pack(">BBHIHI", 0, 1, i, t, 65535, 0) for i, t in marks)
    app = block(bytes([0, mode]) + bytes(12), 4)
    header = b"MPLS0200" + pack(">II", 58, 58 + len(body)) + bytes(24)
    return header + app + body + block(pack(">H", len(marks)) + entries, 4)


def packet(payload, pid=0x1401):
    pes = b"\x00\x00\x01\xbd" + pack(">H", len(payload) + 3) + b"\x80\0\0" + payload
    pad = 183 - len(pes)
    return (
        bytes(4)
        + pack(">BHB", 0x47, 0x4000 | pid, 0x30)
        + bytes([pad])
        + bytes(pad)
        + pes
    )


def menu():
    # One opaque two-pixel object, one button, one PlayPL instruction.
    cmd = pack(">III", 0x22800000, 42, 0)
    btn = pack(">HHBHH", 7, 0, 0, 3, 4) + b"\xff" * 8
    btn += pack(">H", 9) + bytes(4) + b"\xff\xff" + bytes(8) + b"\0\1" + cmd
    page = b"\x05" + bytes(14) + pack(">HHBBHB", 7, 65535, 2, 1, 7, 1) + btn
    body = b"\x80\0\0\0\1" + page
    ics = pack(">HH", 32, 16) + bytes(4) + b"\xc0" + block(body, 3)
    pal = bytes([2, 0, 1, 200, 128, 128, 255])
    obj = b"\0\x09\0\xc0" + block(pack(">HH", 2, 1) + b"\1\1\0\0", 3)
    return packet(
        b"\x18" + block(ics) + b"\x14" + block(pal) + b"\x15" + block(obj) + b"\x80\0\0"
    )


class DiscTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.disc = self.base / "disc"
        self.bdmv = self.disc / "BDMV"
        self.stream = self.bdmv / "STREAM"
        self.stream.mkdir(parents=True)
        (self.bdmv / "PLAYLIST").mkdir()
        self.pl = self.bdmv / "PLAYLIST" / "00042.mpls"
        self.first = playitem(b"31415", 45000, 135000, b"27182")
        self.next = playitem(b"44444", 180000, 315000)
        self.pl.write_bytes(make_pl([self.first, self.next], [(0, 45000), (1, 202500)]))
        self.pls = {"42": playlist(self.pl)}
        (self.stream / "31415.m2ts").touch()

    def test_mark_offset_and_entry(self):
        cmds = [["Move", "R1", 1], ["JumpTitle", 8]]
        route = follow(
            cmds, {"8": {"object": 3}}, {"3": [["PlayMark", 42, "R1"]]}, self.pls
        )
        self.assertEqual(route["trace"], ["title 8", "object 3"])
        self.assertEqual(route["seconds"], 2.5)
        self.assertEqual(route["file"], "44444.m2ts")
        self.assertEqual(route["item"], 1)
        link = follow([["LinkMark", 1]], {}, {}, self.pls, 42)
        self.assertEqual(link["seconds"], route["seconds"])

    def test_continuation_and_angles(self):
        pl = self.pls["42"]
        self.assertEqual(pl["items"][0]["angles"], ["27182.m2ts"])
        self.assertEqual([i["file"] for i in pl["items"]], ["31415.m2ts", "44444.m2ts"])
        self.assertEqual(
            follow([["PlayPI", 42, 1]], {}, {}, self.pls)["file"], "44444.m2ts"
        )
        self.assertEqual(
            follow([["PlayPL", 42]], {}, {}, self.pls)["file"], "31415.m2ts"
        )
        self.assertEqual(pl["seconds"], 5)

    def test_consecutive_repetition(self):
        items = self.pls["42"]["items"]
        repeated = [items[0]] * 80 + [dict(items[0], start=2)] + items
        rows = list(timeline({"items": repeated}))
        self.assertEqual(len(rows), 4)
        self.assertIn("x80", rows[0])

    def test_no_guess_for_dynamic_targets_and_cycles(self):
        for cmd in (
            [["EQ", "R1", 1], ["PlayPL", 42]],
            [["JumpObject", 3]],
            [["PlayMark", 42, "R5"]],
            [["PlayMark", 42, 2]],
            [["LinkPI", 0]],
            [["JumpTitle", 4]],
            [["PlayPI", 42, 5]],
        ):
            with self.subTest(cmd=cmd):
                r = follow(
                    cmd, {"4": {"bdj": "00012"}}, {"3": [["JumpObject", 3]]}, self.pls
                )
                self.assertIn("unresolved", r)
                self.assertNotIn("file", r)
        r = follow(
            [
                ["Move", "R1", "PSR5"],
                ["Sub", "R1", 1],
                ["ButtonPage", "packed:80000001", 0x8000000A],
            ],
            {},
            {},
            {},
        )
        self.assertEqual(r["page"], 10)
        self.assertIn("unresolved", r)

    def test_invalid_mark_and_random_order(self):
        self.pl.write_bytes(make_pl([self.first], [(0, 0)], mode=2))
        pls = {"42": playlist(self.pl)}
        for cmd in (["PlayPL", 42], ["PlayMark", 42, 0]):
            self.assertNotIn("file", follow([cmd], {}, {}, pls))
        self.assertFalse(pls["42"]["marks"][0]["in_bounds"])

    def test_stream_descriptors(self):
        entries = streams(b"\1\x14\1", b"\2\3\4\x14\2", b"\3\5\x14\3", b"\4\6\x14\4")
        self.assertEqual(
            ig_routes(Reader(entries)),
            [
                (None, None, 0x1401),
                (3, 4, 0x1402),
                (5, None, 0x1403),
                (6, None, 0x1404),
            ],
        )

    def test_inventory_and_bad_metadata(self):
        (self.stream / "22222.m2ts").touch()
        self.pl.with_name("00555.mpls").write_bytes(b"MPLS")
        disc = inspect(self.disc, 4096)
        rows = {r["file"]: r for r in disc["inventory"]}
        self.assertFalse(rows["27182.m2ts"]["present"])
        self.assertEqual(rows["22222.m2ts"]["roles"], [])
        self.assertTrue(any("00555.mpls" in msg for msg in disc["warnings"]))
        self.assertIn("42", disc["playlists"])

    def test_source_and_existing_output_protected(self):
        for dest in [self.disc / "reports", self.stream / "reports", self.base]:
            with self.assertRaises((ValueError, FileExistsError)):
                inspect(self.bdmv, 4096, dest)
        self.assertFalse((self.disc / "reports").exists())

    def test_full_ig_path(self):
        path = self.stream / "31415.m2ts"
        path.write_bytes(menu())
        self.pl.write_bytes(
            make_pl([playitem(b"31415", 0, 45000, ig=streams(b"\1\x14\1"))])
        )
        obj = bytes(4) + b"\0\1\0\0\0\1" + pack(">III", 0x22800000, 42, 0)
        (self.bdmv / "MovieObject.bdmv").write_bytes(
            b"MOBJ0200" + bytes(32) + block(obj, 4)
        )
        entry = b"\x40" + bytes(11)
        index = b"INDX0200" + pack(">I", 40) + bytes(28) + block(entry * 2 + b"\0\0", 4)
        (self.bdmv / "index.bdmv").write_bytes(index)
        dest = self.base / "evidence"
        disc = inspect(self.bdmv, 192, dest)
        self.assertEqual(disc["warnings"], [])
        self.assertEqual(disc["first_targets"]["first"]["file"], path.name)
        page = disc["graphics"][0]["pages"][0]
        self.assertEqual(page["origin"], [3, 4])
        self.assertEqual(page["buttons"][0]["routes"]["42"]["file"], path.name)
        self.assertEqual((dest / page["sheet"]).read_bytes()[16:24], pack(">II", 2, 1))
        self.assertNotIn(str(self.base), overview(disc))

    def test_bounded_scan_and_bad_packets(self):
        p = self.stream / "31415.m2ts"
        p.write_bytes(menu() + packet(b"\x18\0\x10\1"))
        warnings = []
        self.assertEqual(len(inspect_ig(p, 0x1401, 384, None, warnings)), 1)
        self.assertTrue(warnings)
        self.assertEqual(len(list(segments(p, 0x1401, 192))), 4)
        p.write_bytes(bytes(192))
        with self.assertRaises(ValueError):
            list(segments(p, 0x1401, 192))
        with self.assertRaises(ValueError):
            bitmap(bytes(4) + block(pack(">HH", 1, 1) + b"\0\x05", 3))


if __name__ == "__main__":
    unittest.main()
