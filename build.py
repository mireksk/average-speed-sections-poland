#!/usr/bin/env python3
"""Turns OpenStreetMap's average-speed enforcement relations into the list of sections, poland.txt.

Usage: build.py OVERPASS.json corrections.json OUT.txt

OVERPASS.json is the answer of the Overpass API to query.overpassql.

Every relation is one section in one direction. Its line is the way along the "section" roads from
the "from" node to the "to" node; a stretch missing from the relation is bridged with a straight
line. Where the node is the camera beside the road, the section ends on the road instead. Relations
that give no usable section are listed on stderr and left out. An answer that lacks many sections of
the list there already is changes nothing.

corrections.json holds what OpenStreetMap lacks or has out of date, found by comparing it with the
register of CANARD, which runs the cameras: "drop" (relation id -> reason) and "add" (sections known
only by their two ends and length, marked "approx" in the output because the line is not the road).
Data (c) OpenStreetMap contributors, ODbL 1.0.
"""
import heapq
import json
import math
import os
import sys
from collections import Counter

BRIDGE_M = 2500  # the longest stretch of road a relation may lack
CAMERA_M = 30  # how far beside the road a camera may stand
CAMERA_TURN = 60  # degrees; a last piece this short and this sharp leads to the camera, not along the road
TOLERANCE_M = 4  # how far the simplified line may be from the real one
LIMITS = range(30, 141)  # km/h
LENGTHS = range(300, 60_001)  # metres
KEPT = 0.9  # the least part of the old list a new one has to have


def distance(a, b):
    x = math.radians(b[1] - a[1]) * math.cos(math.radians((a[0] + b[0]) / 2))
    return 6371008.8 * math.hypot(x, math.radians(b[0] - a[0]))


def line_length(points):
    return sum(distance(a, b) for a, b in zip(points, points[1:]))


def turn(a, b, c):
    """Degrees by which the line a-b-c changes direction at b."""
    k = math.cos(math.radians(b[0]))
    first = math.atan2((b[1] - a[1]) * k, b[0] - a[0])
    second = math.atan2((c[1] - b[1]) * k, c[0] - b[0])
    return abs((math.degrees(first - second) + 540) % 360 - 180)


def without_camera(line):
    """The line without a piece at its end that only leads from the road to the camera."""
    while len(line) > 2 and distance(line[-2], line[-1]) <= CAMERA_M and turn(*line[-3:]) >= CAMERA_TURN:
        line = line[:-1]
    return line


def offset(p, a, b):
    """Metres from p to the segment a-b."""
    k = math.cos(math.radians(a[0]))
    ax, ay = (a[1] - p[1]) * k, a[0] - p[0]
    dx, dy = (b[1] - a[1]) * k, b[0] - a[0]
    t = 0 if dx == dy == 0 else max(0, min(1, -(ax * dx + ay * dy) / (dx * dx + dy * dy)))
    return math.hypot(ax + t * dx, ay + t * dy) * 111195


def simplify(points):
    keep = {0, len(points) - 1}
    stack = [(0, len(points) - 1)]
    while stack:
        a, b = stack.pop()
        far = max(range(a + 1, b), key=lambda i: offset(points[i], points[a], points[b]), default=None)
        if far is not None and offset(points[far], points[a], points[b]) > TOLERANCE_M:
            keep.add(far)
            stack += [(a, far), (far, b)]
    return [points[i] for i in sorted(keep)]


def connected(graph):
    """Which piece of [graph] every point is in: points with the same number are connected."""
    parts = {}
    for number, first in enumerate(graph):
        stack = [first]
        while stack:
            p = stack.pop()
            if p not in parts:
                parts[p] = number
                stack += [q for _, q in graph[p]]
    return parts


def route(ways, a, b, bridge):
    """Shortest line a -> b along [ways], in either direction; None when they do not connect."""
    graph = {a: [], b: []}

    def join(p, q, cost):
        graph.setdefault(p, []).append((cost, q))
        graph.setdefault(q, []).append((cost, p))

    for line in ways:
        for p, q in zip(line, line[1:]):
            join(p, q, distance(p, q))
    if bridge:
        # Only between roads that do not connect, the shortest gaps first: a bridge between connected
        # ones would be a short cut past a mapped bend.
        parts = connected(graph)
        ends = sorted({a, b} | {p for line in ways for p in (line[0], line[-1])})
        gaps = sorted((distance(p, q), p, q) for i, p in enumerate(ends) for q in ends[i + 1:] if parts[p] != parts[q])
        for gap, p, q in gaps:
            if gap <= BRIDGE_M and parts[p] != parts[q]:
                join(p, q, gap)
                old, new = parts[q], parts[p]
                parts = {point: new if part == old else part for point, part in parts.items()}
    best, back, queue = {a: 0}, {}, [(0, a)]
    while queue:
        d, p = heapq.heappop(queue)
        if p == b:
            line = [p]
            while line[-1] != a:
                line.append(back[line[-1]])
            return line[::-1]
        if d > best[p]:
            continue
        for step, q in graph[p]:
            if d + step < best.get(q, math.inf):
                best[q], back[q] = d + step, p
                heapq.heappush(queue, (d + step, q))
    return None


def road_name(refs):
    """What drivers call the road most of [refs] name: A4, S7, DK50, DW403."""
    names = Counter(ref.split(";")[0].strip() for ref in refs if ref)
    if not names:
        return ""
    name = names.most_common(1)[0][0]
    return {1: "DK", 2: "DK", 3: "DW"}.get(len(name), "") + name if name.isdigit() else name


def section(relation, roads=None):
    """The section of a relation, or the reason there is none. [roads]: way id -> number of the road."""
    tags = relation["tags"]
    if not tags.get("maxspeed", "").isdigit():
        return None, "no maxspeed"
    if int(tags["maxspeed"]) not in LIMITS:
        return None, f"a limit of {tags['maxspeed']} km/h"
    ends = {"from": [], "to": []}
    ways, refs = [], []
    for m in relation["members"]:
        if m["type"] == "node" and m["role"] in ends:
            ends[m["role"]].append((m["lat"], m["lon"]))
        elif m["type"] == "way" and m["role"] == "section" and len(m["geometry"]) > 1:
            ways.append([(p["lat"], p["lon"]) for p in m["geometry"]])
            refs.append((roads or {}).get(m["ref"]))
    if not ends["from"] or not ends["to"] or not ways:
        return None, "no from, to or section member"
    # Several nodes mean several gantries or lanes: the longest line is the outer pair.
    for bridge in (False, True):
        lines = [route(ways, a, b, bridge) for a in ends["from"] for b in ends["to"]]
        lines = [line for line in lines if line and len(line) > 1]
        if lines:
            break
    if not lines:
        return None, "the roads do not connect from and to"
    line = max(lines, key=line_length)
    line = without_camera(without_camera(line)[::-1])[::-1]
    if round(line_length(line)) not in LENGTHS:
        return None, f"{line_length(line):.0f} m long"
    if not all(49 < lat < 55 and 14 < lon < 24.2 for lat, lon in line):
        return None, "not in Poland"
    return {
        "id": relation["id"],
        "ref": f"{road_name(refs)} {tags.get('ref', '').replace(';', ' ')}".strip(),
        "limit": int(tags["maxspeed"]),
        "length": round(line_length(line)),
        "line": [[round(v, 5) for v in p] for p in simplify(line)],
    }, None


def rows(path):
    """How many sections the list at [path] has; 0 when there is none."""
    if not os.path.exists(path):
        return 0
    with open(path, encoding="utf-8") as f:
        return sum(not line.startswith("#") for line in f)


def main(source, corrections, target):
    with open(corrections, encoding="utf-8") as f:
        fixes = json.load(f)
    with open(source, encoding="utf-8") as f:
        answer = json.load(f)
    if "remark" in answer:  # the server gave up half way, with what it had until then
        sys.exit(f"the answer is not whole: {answer['remark']}")
    relations = [e for e in answer["elements"] if e["type"] == "relation"]
    roads = {e["id"]: e.get("tags", {}).get("ref") for e in answer["elements"] if e["type"] == "way"}
    sections = []
    for relation in sorted(relations, key=lambda r: r["id"]):
        if str(relation["id"]) in fixes["drop"]:
            continue
        result, problem = section(relation, roads)
        if result:
            sections.append(result)
        else:
            print(f"left out: relation {relation['id']} {relation['tags'].get('ref', '')}: {problem}", file=sys.stderr)
    from_osm = len(sections)
    for extra in fixes["add"]:
        for line in (extra["line"], extra["line"][::-1]):
            sections.append({
                "id": 0, "ref": extra["name"], "limit": extra["limit"], "length": extra["length"],
                "line": line, "approx": True,
            })
    before = rows(target)
    if len(sections) < before * KEPT:
        sys.exit(f"only {len(sections)} sections, the list has {before}: nothing written")
    with open(target, "w", encoding="utf-8", newline="\n") as f:
        f.write("# Average-speed sections, Poland. © OpenStreetMap contributors, ODbL 1.0\n")
        f.write(f"# {answer['osm3s']['timestamp_osm_base'][:10]}; id;ref;limit km/h;length m;approx;lat,lon lat,lon ...\n")
        for s in sections:
            points = " ".join(f"{lat},{lon}" for lat, lon in s["line"])
            f.write(f"{s['id']};{s['ref']};{s['limit']};{s['length']};{int(s.get('approx', False))};{points}\n")
        f.write("# end\n")
    print(f"{from_osm} sections of {len(relations)} relations, {len(sections) - from_osm} added", file=sys.stderr)


if __name__ == "__main__":
    main(*sys.argv[1:])
