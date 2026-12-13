"""Scenario matrix for the Seer ground-truth factory. Runs ON the VM next to the CARLA server.

A scenario is a pair of physical variants that share one pre-crash state:
  X  the "runner" car moves into the conflict (pulls out / turns across / changes lane) at speed,
     the other car holds its course and speed.
  Y  the runner holds back (creeps at walking pace / keeps its lane) and the other car
     veers into it.
The runner's driver always claims Y, the other driver always claims X. One CARLA pair (X, Y)
gives two cases: truth = X and truth = Y. The runner is car A or car B, so which story is true
is balanced against both car letter and road role.

Geometry comes from junction movements (CARLA Junction.get_waypoints: one (entry, exit) pair per
lane path through the junction) or from a straight road with two same-direction lanes.
"""
import math
import re

import carla

BANNED = re.compile(r"collid|crash|hit|impact|strike|struck|spin|rest|damage|wreck", re.I)
MPH = 2.23694
CREEP = 1.8  # m/s, "walking pace"


def wrap(a):
    return (a + 180.0) % 360.0 - 180.0


def movement(e, x):
    d = wrap(x.transform.rotation.yaw - e.transform.rotation.yaw)
    if abs(d) < 20:
        return "straight"
    return "left" if d < 0 else "right"  # CARLA/UE yaw grows clockwise seen from above


def wp_xyy(w):
    t = w.transform
    return (t.location.x, t.location.y, t.rotation.yaw)


def path_through(e, x, back=60.0, fwd=40.0):
    """Polyline [(x,y,yaw)] from `back` m before entry e, through the junction lane, to `fwd` m after exit x."""
    pts = []
    for d in range(int(back), 0, -1):
        p = e.previous(float(d))
        if p:
            pts.append(wp_xyy(p[0]))
    pts.append(wp_xyy(e))
    for w in e.next_until_lane_end(1.0):
        pts.append(wp_xyy(w))
    for d in range(1, int(fwd)):
        n = x.next(float(d))
        if n:
            pts.append(wp_xyy(n[0]))
    # drop duplicates closer than 0.3 m
    out = [pts[0]]
    for p in pts[1:]:
        if math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) > 0.3:
            out.append(p)
    return out


def arclen(path):
    s = [0.0]
    for a, b in zip(path, path[1:]):
        s.append(s[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    return s


def seg_intersect(p1, p2, q1, q2):
    d = (p2[0] - p1[0]) * (q2[1] - q1[1]) - (p2[1] - p1[1]) * (q2[0] - q1[0])
    if abs(d) < 1e-9:
        return None
    t = ((q1[0] - p1[0]) * (q2[1] - q1[1]) - (q1[1] - p1[1]) * (q2[0] - q1[0])) / d
    u = ((q1[0] - p1[0]) * (p2[1] - p1[1]) - (q1[1] - p1[1]) * (p2[0] - p1[0])) / d
    if 0 <= t <= 1 and 0 <= u <= 1:
        return t, u
    return None


def crossing(pa, pb):
    """Arc lengths (sA, sB) at the first crossing of two polylines, or None."""
    sa, sb = arclen(pa), arclen(pb)
    for i in range(len(pa) - 1):
        for j in range(len(pb) - 1):
            r = seg_intersect(pa[i], pa[i + 1], pb[j], pb[j + 1])
            if r:
                return sa[i] + r[0] * (sa[i + 1] - sa[i]), sb[j] + r[1] * (sb[j + 1] - sb[j])
    return None


def point_at(path, s):
    S = arclen(path)
    for i in range(len(path) - 1):
        if S[i + 1] >= s:
            f = (s - S[i]) / max(1e-6, S[i + 1] - S[i])
            x = path[i][0] + f * (path[i + 1][0] - path[i][0])
            y = path[i][1] + f * (path[i + 1][1] - path[i][1])
            return x, y, math.degrees(math.atan2(path[i + 1][1] - path[i][1], path[i + 1][0] - path[i][0]))
    raise ValueError("s beyond path")


def junction_layouts(m, kind, per_junction=2):
    """Usable (path_main, path_runner, junction_id) for kind in tbone | leftturn, up to
    per_junction per junction with distinct approach roads. A T-bone runner may go straight
    across or turn left out of a side street (T-junctions)."""
    juncs = {}
    for w in m.generate_waypoints(2.0):
        if w.is_junction:
            juncs[w.get_junction().id] = w.get_junction()
    out = []
    for jid in sorted(juncs):
        j = juncs[jid]
        mv = [(e, x, movement(e, x)) for e, x in j.get_waypoints(carla.LaneType.Driving)]
        roads = set()
        for ea, xa, ma in mv:
            if ma != "straight":
                continue
            for eb, xb, mb in mv:
                key = (ea.road_id, eb.road_id)
                if key in roads or len(roads) >= per_junction:
                    continue
                d = abs(wrap(eb.transform.rotation.yaw - ea.transform.rotation.yaw))
                if kind == "tbone" and mb in ("straight", "left") and 75 < d < 105:
                    pass
                elif kind == "leftturn" and mb == "left" and d > 165:
                    pass
                else:
                    continue
                pa, pb = path_through(ea, xa), path_through(eb, xb)
                c = crossing(pa, pb)
                if c and c[0] > 35 and c[1] > 35:
                    if kind == "tbone":  # paths must cut across, not merge, where they meet
                        cut = abs(wrap(point_at(pa, c[0])[2] - point_at(pb, c[1])[2]))
                        if not 65 < cut < 115:
                            continue
                    roads.add(key)
                    out.append((pa, pb, f"{jid}{'abc'[len(roads) - 1]}"))
    return out


def straight_layouts(m, need_back=45.0, need_fwd=45.0):
    """Two same-direction adjacent lanes, straight and junction-free over the window."""
    out, used = [], set()
    for w in m.generate_waypoints(10.0):
        if w.is_junction or w.lane_type != carla.LaneType.Driving:
            continue
        l = w.get_left_lane()
        if not l or l.lane_type != carla.LaneType.Driving or (l.lane_id > 0) != (w.lane_id > 0):
            continue
        if w.road_id in used:
            continue
        ok, pts = True, []
        for d in [-need_back + i for i in range(0, int(need_back + need_fwd), 2)]:
            n = w.previous(-d) if d < 0 else (w.next(d) if d > 0 else [w])
            if not n or n[0].is_junction or abs(wrap(n[0].transform.rotation.yaw - w.transform.rotation.yaw)) > 4:
                ok = False
                break
        if not ok:
            continue
        def lane_path(base):
            p = []
            for d in range(int(need_back), 0, -1):
                p.append(wp_xyy(base.previous(float(d))[0]))
            p.append(wp_xyy(base))
            for d in range(1, int(need_fwd)):
                p.append(wp_xyy(base.next(float(d))[0]))
            return p
        out.append((lane_path(w), lane_path(l), w.road_id))
        used.add(w.road_id)
    return out


# ---------------------------------------------------------------- stories (template, no outcome words)
def _mph(v):
    return int(round(v * MPH))


def stories(kind, runner, v_main, v_run):
    """Return {"A": text, "B": text}: runner's driver claims Y, the other driver claims X."""
    other = "B" if runner == "A" else "A"
    col = {"A": "blue", "B": "red"}
    car = {"A": "blue sedan", "B": "red coupe"}
    R, O = runner, other
    if kind == "tbone":
        x = (f"I was driving the {car[O]} straight along the main road at about {_mph(v_main)} mph. "
             f"The {col[R]} car pulled out of the side street at about {_mph(v_run)} mph without stopping, "
             f"right across my lane. I had no time to brake.")
        y = (f"I was driving the {car[R]}. I stopped at the line of the side street, then eased forward "
             f"at walking pace, about {_mph(CREEP)} mph, to see past the corner. The {col[O]} car was doing "
             f"about {_mph(v_main)} mph and steered toward me instead of keeping to its lane.")
    elif kind == "leftturn":
        x = (f"I was driving the {car[O]} straight through the junction at about {_mph(v_main)} mph. "
             f"The {col[R]} car coming the other way turned left across my lane at about {_mph(v_run)} mph "
             f"without waiting for me to pass.")
        y = (f"I was driving the {car[R]} and waiting to turn left. I was barely rolling, about "
             f"{_mph(CREEP)} mph, while I waited for a gap. The {col[O]} car coming the other way was doing "
             f"about {_mph(v_main)} mph and swerved out of its lane toward me.")
    elif kind == "sideswipe":
        x = (f"I was driving the {car[O]} in my own lane at about {_mph(v_main)} mph. The {col[R]} car "
             f"in the next lane moved over into my lane without signalling, right next to me.")
        y = (f"I was driving the {car[R]} and kept to my lane the whole time at about {_mph(v_run)} mph. "
             f"The {col[O]} car in the next lane drifted over into my lane.")
    else:
        raise ValueError(kind)
    out = {O: x, R: y}
    for t in out.values():
        assert not BANNED.search(t), t
    return out


# ---------------------------------------------------------------- matrix
def matrix(m, town="t10"):
    """Yield scenario dicts in delivery order (known-good T-bones first)."""
    tb = junction_layouts(m, "tbone")
    lt = junction_layouts(m, "leftturn")
    st = straight_layouts(m)
    specs = []
    speed_pairs = {"tbone": [(9.0, 7.0), (11.0, 8.0), (10.0, 6.0)], "leftturn": [(10.0, 6.0), (8.0, 5.0)],
                   "sideswipe": [(10.0, 10.0), (12.0, 12.0)]}
    for kind, lays in (("tbone", tb), ("leftturn", lt), ("sideswipe", st)):
        k = 0
        for li, (pm, pr, jid) in enumerate(lays):
            for si, (vm, vr) in enumerate(speed_pairs[kind]):
                runner = "AB"[k % 2]
                k += 1
                specs.append(dict(pair_id=f"{kind}_{town}_j{jid}_v{si}_r{runner}", kind=kind, junction=jid,
                                  runner=runner, v_main=vm, v_run=vr, path_main=pm, path_run=pr))
    # interleave kinds so a partial run is still balanced
    by = {}
    for s in specs:
        by.setdefault(s["kind"], []).append(s)
    order = []
    while any(by.values()):
        for kind in ("tbone", "leftturn", "sideswipe"):
            if by.get(kind):
                order.append(by[kind].pop(0))
    return order
