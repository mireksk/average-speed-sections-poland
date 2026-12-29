#!/usr/bin/env python3
"""Tests of build.py: python -m unittest"""
import json
import math
import os
import tempfile
import unittest

import build

DATE = "2026-12-21"


def at(east, north):
    """A point [east] and [north] metres from a place in Poland."""
    return 52 + north / 111195, 20 + east / 111195 / math.cos(math.radians(52))


def relation(start, end, *roads, limit="120"):
    def node(role, p):
        return {"type": "node", "role": role, "lat": p[0], "lon": p[1]}

    ways = [{"type": "way", "ref": i, "role": "section", "geometry": [{"lat": lat, "lon": lon} for lat, lon in road]} for i, road in enumerate(roads)]
    return {"type": "relation", "id": 1, "tags": {"maxspeed": limit, "ref": "T"}, "members": [node("from", start), node("to", end), *ways]}


class SectionTest(unittest.TestCase):
    def check(self, rel, length, end):
        result, problem = build.section(rel)
        self.assertIsNone(problem)
        self.assertAlmostEqual(result["length"], length, delta=5)
        self.assertLess(build.distance(result["line"][-1], end), 3)

    def test_a_camera_beside_the_road_is_not_the_end_of_the_road(self):
        road = [at(0, 0), at(1000, 0), at(2000, 0), at(2000, 15)]
        self.check(relation(road[0], road[-1], road), 2000, at(2000, 0))

    def test_a_stretch_the_relation_lacks_is_bridged(self):
        self.check(relation(at(0, 0), at(3000, 0), [at(0, 0), at(1000, 0)], [at(1400, 0), at(3000, 0)]), 3000, at(3000, 0))

    def test_a_bridge_is_no_short_cut_past_a_mapped_bend(self):
        # The bend is far longer than the straight line between its ends, or the bridge would not tempt.
        bend = [at(0, 0), at(0, 2000), at(300, 2000), at(300, 0)]
        self.check(relation(at(0, 0), at(1500, 0), bend, [at(500, 0), at(1500, 0)]), 2000 + 300 + 2000 + 200 + 1000, at(1500, 0))


    def test_a_section_that_cannot_be_one_is_left_out(self):
        self.assertIn("long", build.section(relation(at(0, 0), at(178, 0), [at(0, 0), at(178, 0)]))[1])
        self.assertIn("limit", build.section(relation(at(0, 0), at(2000, 0), [at(0, 0), at(2000, 0)], limit="500"))[1])
        self.assertIn("Poland", build.section(relation((40.0, 20.0), (40.02, 20.0), [(40.0, 20.0), (40.02, 20.0)]))[1])

    def test_the_road_is_named_the_way_drivers_know_it(self):
        for refs, name in ((["A4;5", "A4"], "A4 T"), (["50"], "DK50 T"), (["403", "403", "S3"], "DW403 T"), ([None], "T")):
            roads = [[at(i * 1000, 0), at((i + 1) * 1000, 0)] for i in range(len(refs))]
            rel = relation(at(0, 0), at(len(refs) * 1000, 0), *roads)
            result, _ = build.section(rel, {i: ref for i, ref in enumerate(refs) if ref})
            self.assertEqual(result["ref"], name)


class MainTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source, self.corrections, self.target = (
            os.path.join(folder.name, name) for name in ("osm.json", "corrections.json", "out.txt"))
        extra = {"name": "A1 Wąsosz", "limit": 120, "length": 5000, "line": [at(0, 0), at(5000, 0)]}
        self.write(self.corrections, {"drop": {"7": "gone"}, "add": [extra]})

    def write(self, path, data):
        with open(path, "wb") as f:
            f.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def run_with(self, count, **more):
        elements = [dict(relation(at(0, 0), at(2000, 0), [at(0, 0), at(2000, 0)]), id=i + 1) for i in range(count)]
        self.write(self.source, {"osm3s": {"timestamp_osm_base": DATE + "T10:00:00Z"}, "elements": elements, **more})
        build.main(self.source, self.corrections, self.target)
        with open(self.target, "rb") as f:
            return f.read()

    def test_the_list_is_written_the_same_on_every_system(self):
        text = self.run_with(8)
        self.assertNotIn(b"\r", text)
        lines = text.decode("utf-8").splitlines()
        self.assertIn("© OpenStreetMap", lines[0])
        self.assertTrue(lines[1].startswith(f"# {DATE};"))
        self.assertEqual([row.split(";")[0] for row in lines[2:-1]], ["1", "2", "3", "4", "5", "6", "8", "0", "0"])
        self.assertEqual(lines[-1], "# end", "without it a list cut off on the way cannot be told from a whole one")

    def test_an_answer_that_lacks_many_sections_changes_nothing(self):
        before = self.run_with(40)
        with self.assertRaises(SystemExit):
            self.run_with(20)
        with open(self.target, "rb") as f:
            self.assertEqual(f.read(), before)
        self.run_with(39)

    def test_an_answer_the_server_broke_off_is_refused(self):
        with self.assertRaises(SystemExit):
            self.run_with(8, remark="runtime error: Query timed out")
        self.assertFalse(os.path.exists(self.target))


if __name__ == "__main__":
    unittest.main()
