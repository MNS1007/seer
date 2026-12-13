"""Stress-test pairs for Seer: the same X/Y pairs as build_dataset.py plus something the 2-car planar sim does not
model. Runs ON the VM next to the CARLA server. Never calls load_world. Results: docs/obstacles.md.

  python3 obstacle_scenarios.py [N_PAIRS] [OUT_DIR]     # default 6 pairs, ~/seer_data/cases_obstacle
  PAIRS=id1,id2 (default: pairs that already passed build_dataset.py)

MODE=van (default): (1) run X and Y without the van to see where each car goes after contact; (2) place a parked
white van broadside across the post-contact path of one car in one variant, at a spot the other variant's cars never
come near (MIN_CLEAR); (3) rerun both and keep the pair only if the van changes that car's rest pose (> MIN_SHIFT) and
is untouched before the car-car contact. BRAKE_DELAY (ticks) defers the post-contact brake so cars travel far enough.
MODE=chain: a black van drives straight (CHAIN_V m/s) and hits the wreck in one variant only (second impact).
MODE=equal: no obstacle; sweep BRAKE_DELAY (DELAYS) and/or runner speed (VRUNS) for pairs whose per-car travel
differs by < EQ_TOL m between X and Y while the rest poses still differ (> 3 m or 45 deg).
"""
import json
import math
import os
import sys
import time

import carla
import numpy as np

import build_dataset as B
import scenarios as S

OBS_MODEL, OBS_COLOUR = "vehicle.mercedes.sprinter", "255,255,255"
VAN_L, VAN_W = 2.95, 1.0          # half extents (m)
FRACS = (0.4, 0.55, 0.3, 0.7)    # where along the post-contact path to put the van
MIN_TRAVEL = float(os.environ.get("MIN_TRAVEL", 4.0))   # m a car must travel after contact
MIN_CLEAR = float(os.environ.get("MIN_CLEAR", 3.2))     # m from van to every car position it must not touch
MIN_SHIFT = float(os.environ.get("MIN_SHIFT", 2.0))     # m the obstacle must move car L's rest pose
BRAKE_DELAY = int(os.environ.get("BRAKE_DELAY", 20))  # ticks the drivers coast after contact before braking


class CarProxy:
    """Car wrapper: run_episode brakes both cars on the contact tick; here the brake lands BRAKE_DELAY
    ticks later (drivers react after ~1 s), so the cars travel far enough after contact for a van to matter."""
    def __init__(self, a, ow):
        self._a, self._ow = a, ow

    def __getattr__(self, k):
        return getattr(self._a, k)

    def apply_control(self, ctrl):
        self._ow.pending.append((len(self._ow.ticks) + BRAKE_DELAY, self._a, ctrl))


class SensorProxy:
    """Collision sensor wrapper: contacts with the van are logged apart, so run_episode's car-car
    contact test still means car-car."""
    def __init__(self, a, ow):
        self._a, self._ow = a, ow

    def __getattr__(self, k):
        return getattr(self._a, k)

    def listen(self, cb):
        ow = self._ow

        def f(ev):
            if ow.obstacle is not None and ev.other_actor.id == ow.obstacle.id:
                ow.obs_events.append(ev.frame)
                return
            cb(ev)
        self._a.listen(f)


class ObsWorld:
    """World proxy that spawns the van right after run_episode clears old vehicles."""
    def __init__(self, world, obs):
        self._w, self._obs, self.obstacle, self.obs_events, self.ticks = world, obs, None, [], []
        self.pending, self._braked = [], False

    def __getattr__(self, k):
        return getattr(self._w, k)

    def tick(self, *a):
        now = len(self.ticks)
        for due, actor, ctrl in [p for p in self.pending if p[0] <= now]:
            actor.apply_control(ctrl)
        self.pending = [p for p in self.pending if p[0] > now]
        mv = (self._obs or {}).get("moving")
        if mv and self.obstacle is not None:   # MODE=chain: third car drives straight until its first contact
            if not self.obs_events:
                self.obstacle.set_target_velocity(carla.Vector3D(mv["vx"], mv["vy"], 0.0))
                self.obstacle.set_target_angular_velocity(carla.Vector3D(0, 0, 0))
            elif not self._braked:
                self.obstacle.apply_control(carla.VehicleControl(throttle=0.0, brake=1.0, hand_brake=True))
                self._braked = True
        fr = self._w.tick(*a)
        self.ticks.append(fr)
        return fr

    def try_spawn_actor(self, b, tf):
        if self.obstacle is None and self._obs:
            o = self._obs
            vb = self._w.get_blueprint_library().find(o.get("model", OBS_MODEL))
            if vb.has_attribute("color"):
                vb.set_attribute("color", o.get("rgb", OBS_COLOUR))
            vb.set_attribute("role_name", "obstacle")
            for dz in (0.3, 0.8, 1.5):
                self.obstacle = self._w.try_spawn_actor(
                    vb, carla.Transform(carla.Location(o["x"], o["y"], o["z"] + dz), carla.Rotation(yaw=o["yaw"])))
                if self.obstacle is not None:
                    break
            if self.obstacle is None:
                raise RuntimeError("obstacle spawn failed")
            if not o.get("moving"):
                self.obstacle.apply_control(carla.VehicleControl(throttle=0.0, brake=1.0, hand_brake=True))
        a = self._w.try_spawn_actor(b, tf)
        return None if a is None else CarProxy(a, self)

    def spawn_actor(self, b, tf, attach_to=None):
        if isinstance(attach_to, CarProxy):
            attach_to = attach_to._a
        a = self._w.spawn_actor(b, tf, attach_to=attach_to) if attach_to is not None else self._w.spawn_actor(b, tf)
        return SensorProxy(a, self) if b.id == "sensor.other.collision" else a


def run_obs(world, bp, spec, spawns, cam_tf, variant, obs):
    ow = ObsWorld(world, obs)
    r = B.run_episode(ow, bp, spec, spawns, cam_tf, variant)
    if ow.obstacle is not None and r.get("ok"):
        t = ow.obstacle.get_transform()
        r["obs_rest"] = dict(x=t.location.x, y=t.location.y, yaw=t.rotation.yaw)
        # tick index of first van contact (ticks[0] is run_episode's t0, ticks[i+1] is loop tick i)
        first = min(ow.obs_events) if ow.obs_events else None
        r["obs_first_tick"] = None if first is None else next(
            (i - 1 for i, fr in enumerate(ow.ticks) if fr >= first), None)
    return r


def van_box(o):
    return B.car_box(o["x"], o["y"], o["yaw"], L=VAN_L, Wd=VAN_W)


def dist_pts_to_box(pts, o):
    """Min distance from points to the van rectangle."""
    c, s = math.cos(math.radians(o["yaw"])), math.sin(math.radians(o["yaw"]))
    best = 1e9
    for x, y in pts:
        dx, dy = x - o["x"], y - o["y"]
        a, b = c * dx + s * dy, -s * dx + c * dy
        ex, ey = max(0.0, abs(a) - VAN_L), max(0.0, abs(b) - VAN_W)
        best = min(best, math.hypot(ex, ey))
    return best


def post_path(log, hit, L):
    return [(r[L]["x"], r[L]["y"]) for r in log[hit:]]


def path_len(p):
    return sum(math.hypot(p[i + 1][0] - p[i][0], p[i + 1][1] - p[i][1]) for i in range(len(p) - 1))


def candidates(base):
    """Van placements in the post-contact path of one car in one variant, clear of everything else."""
    out = []
    for V in ("X", "Y"):
        other = "Y" if V == "X" else "X"
        r = base[V]
        for L in "AB":
            pp = post_path(r["log"], r["hit"], L)
            D = path_len(pp)
            if D < MIN_TRAVEL:
                continue
            for fr in FRACS:
                acc, i = 0.0, 0
                while i < len(pp) - 1 and acc < fr * D:
                    acc += math.hypot(pp[i + 1][0] - pp[i][0], pp[i + 1][1] - pp[i][1]); i += 1
                j = min(len(pp) - 1, i + 3)
                hx, hy = pp[j][0] - pp[max(0, i - 3)][0], pp[j][1] - pp[max(0, i - 3)][1]
                n = math.hypot(hx, hy)
                if n < 0.2:
                    continue
                hx, hy = hx / n, hy / n
                o = dict(x=pp[i][0] + hx * 2.4, y=pp[i][1] + hy * 2.4,
                         yaw=math.degrees(math.atan2(hy, hx)) + 90.0)
                excl = [(q[K]["x"], q[K]["y"]) for q in base[other]["log"] for K in "AB"]
                excl += [(q[K]["x"], q[K]["y"]) for q in r["log"][:r["hit"] + 1] for K in "AB"]
                clear = dist_pts_to_box(excl, o)
                if clear < MIN_CLEAR:
                    continue
                out.append(dict(variant=V, car=L, frac=fr, post_travel_m=round(D, 2), clearance_m=round(clear, 2), **o))
    out.sort(key=lambda c: (-c["post_travel_m"], abs(c["frac"] - 0.45)))
    return out


MODE = os.environ.get("MODE", "van")   # van | equal | chain
CHAIN_CLEAR = float(os.environ.get("CHAIN_CLEAR", 3.0))
CHAIN_MODEL = os.environ.get("CHAIN_MODEL", "vehicle.lincoln.mkz_2020")
CHAIN_RGB, CHAIN_V = "15,15,15", float(os.environ.get("CHAIN_V", 6.0))


def chain_candidates(base, m):
    """MODE=chain: a black third car drives straight down a lane and reaches the rest spot of car L in variant V
    ~0.8 s after the car-car contact (second impact), while staying >= CHAIN_CLEAR m from both cars at every tick of the
    other variant (it drives past) and of V before arrival. Its path is mostly on the road."""
    out = []
    for V in ("X", "Y"):
        other = "Y" if V == "X" else "X"
        r = base[V]
        for L in "AB":
            P = r["rest"][L]
            arr = r["hit"] + 16
            wp0 = m.get_waypoint(carla.Location(P["x"], P["y"], 0.0))
            lanes = [w for w in (wp0, wp0.get_left_lane(), wp0.get_right_lane())
                     if w is not None and w.lane_type == carla.LaneType.Driving]
            yaws = [w.transform.rotation.yaw for w in lanes] + [float(a) for a in range(0, 360, 45)]
            for yaw in yaws:
                dx, dy = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
                back = CHAIN_V * arr * B.DT
                sx, sy = P["x"] - dx * back, P["y"] - dy * back
                pos = lambda k: (sx + dx * CHAIN_V * k * B.DT, sy + dy * CHAIN_V * k * B.DT)
                on_road = sum(m.get_waypoint(carla.Location(sx + dx * d, sy + dy * d, 0.5), project_to_road=False)
                              is not None for d in np.arange(0, back, 2.0)) >= 0.8 * len(np.arange(0, back, 2.0))
                if not on_road:
                    continue
                clear_o = min(math.hypot(pos(k)[0] - q[K]["x"], pos(k)[1] - q[K]["y"])
                              for k, q in enumerate(base[other]["log"]) for K in "AB")
                Oc = "B" if L == "A" else "A"   # in V: clear of both cars before contact, of the other car until arrival
                clear_v = min(math.hypot(pos(k)[0] - q[K]["x"], pos(k)[1] - q[K]["y"])
                              for k, q in enumerate(r["log"][:arr]) for K in "AB" if k < r["hit"] or K == Oc)
                if min(clear_o, clear_v) < CHAIN_CLEAR:
                    continue
                pre = pos(B.SETTLE)
                out.append(dict(variant=V, car=L, x=sx, y=sy, yaw=yaw, model=CHAIN_MODEL, rgb=CHAIN_RGB,
                                moving=dict(vx=dx * CHAIN_V, vy=dy * CHAIN_V, v=CHAIN_V), pre_xy=pre,
                                clearance_m=round(min(clear_o, clear_v), 2), arrive_tick=arr))
    out.sort(key=lambda c: -c["clearance_m"])
    return out
EQ_TOL = float(os.environ.get("EQ_TOL", 2.0))   # MODE=equal: max |travel_X - travel_Y| per car (m)
VRUNS = [float(x) for x in os.environ.get("VRUNS", "").split(",") if x]   # MODE=equal: runner speeds to try
DELAYS = [int(x) for x in os.environ.get("DELAYS", "0,10,20,30,40").split(",")]


def equal_try(world, bp, spec, pl, out, town):
    """MODE=equal: no van. Search the post-contact brake delay for a pair where each car travels about the same
    distance (pre_crash -> rest) in X and in Y (|dX - dY| < 2 m per car), while the rest poses still differ
    (> 3 m or > 45 deg for some car). Defeats the 'who travelled further' shortcut."""
    global BRAKE_DELAY
    tried = []
    for delay in DELAYS:
        BRAKE_DELAY = delay
        for cam_tf in pl["cams"]:
            pl["cam_tf"] = cam_tf
            runs, why, retry = {}, None, False
            for V in ("X", "Y"):
                r = run_obs(world, bp, spec, pl["spawns"], cam_tf, V, None)
                if not r["ok"]:
                    why = f"{V}: {r['why']}"; break
                bad = B.check(pl, r)
                if bad:
                    why, retry = f"{V}: {bad[0]}", bad[1]; break
                runs[V] = r
            if not retry:
                break
        if why:
            tried.append(dict(delay=delay, why=why)); continue
        trav = {V: {K: round(math.hypot(runs[V]["rest"][K]["x"] - runs[V]["pre"][K]["x"],
                                        runs[V]["rest"][K]["y"] - runs[V]["pre"][K]["y"]), 2) for K in "AB"} for V in "XY"}
        dpos = {K: round(math.hypot(runs["X"]["rest"][K]["x"] - runs["Y"]["rest"][K]["x"],
                                    runs["X"]["rest"][K]["y"] - runs["Y"]["rest"][K]["y"]), 2) for K in "AB"}
        dyaw = {K: round(abs(S.wrap(runs["X"]["rest"][K]["yaw"] - runs["Y"]["rest"][K]["yaw"])), 1) for K in "AB"}
        dtrav = {K: round(abs(trav["X"][K] - trav["Y"][K]), 2) for K in "AB"}
        dpre = max(math.hypot(runs["X"]["pre"][K]["x"] - runs["Y"]["pre"][K]["x"],
                              runs["X"]["pre"][K]["y"] - runs["Y"]["pre"][K]["y"]) for K in "AB")
        t = dict(delay=delay, travel=trav, dtravel=dtrav, dpos=dpos, dyaw=dyaw)
        tried.append(t)
        if max(dtrav.values()) < EQ_TOL and (max(dpos.values()) > 3.0 or max(dyaw.values()) > 45.0) and dpre <= 0.3:
            ids = B.write_cases(out, spec, pl, runs, town, "heldout")
            for cid, meta, truth in ids:
                meta.update(hard_kind="equal_travel", brake_delay_s=delay * B.DT, travel_m=trav,
                            rest_diff=dict(pos_m=dpos, yaw_deg=dyaw))
                json.dump(meta, open(os.path.join(out, cid, "meta.json"), "w"), indent=1)
            return dict(cases=[i[0] for i in ids], **t)
    return dict(why="no equal-travel delay", tried=tried)


def ground_z(world, x, y, z0):
    try:
        p = world.ground_projection(carla.Location(x, y, z0 + 5.0), 20.0)
        if p is not None:
            return p.location.z
    except (RuntimeError, AttributeError):
        pass
    return z0


def main():
    n_pairs = int(sys.argv[1]) if len(sys.argv) > 1 else 6
    out = os.path.expanduser(sys.argv[2] if len(sys.argv) > 2 else "~/seer_data/cases_obstacle")
    os.makedirs(out, exist_ok=True)
    have = sorted({d[:-3] for d in os.listdir(os.path.expanduser("~/seer_data/cases")) if d[-3:] in ("_tx", "_ty")})
    want = [p for p in os.environ.get("PAIRS", "").split(",") if p] or have
    if MODE == "equal" and not os.environ.get("PAIRS"):
        want = None
    client = carla.Client("localhost", 2000); client.set_timeout(60)
    world = client.get_world()
    town = world.get_map().name.split("/")[-1]
    s = world.get_settings(); orig = world.get_settings()
    s.synchronous_mode = True; s.fixed_delta_seconds = B.DT
    s.substepping = True; s.max_substep_delta_time = 0.01; s.max_substeps = 10
    world.apply_settings(s)
    log = open(os.path.join(out, "..", "obstacle_log.jsonl"), "a")
    try:
        m, bp = world.get_map(), world.get_blueprint_library()
        specs = {x["pair_id"]: x for x in S.matrix(m, town="t10" if "Town10" in town else town.lower())}
        # tbone first: the side-street car is shoved furthest after contact
        order = sorted([p for p in (want or specs) if p in specs], key=lambda p: (not p.startswith("tbone"), p))
        done = 0
        for pid in order:
            if done >= n_pairs:
                break
            if os.path.exists(os.path.join(out, pid + "_tx")):
                print("exists", pid); done += 1; continue
            t0 = time.time()
            spec, rec = specs[pid], dict(pair_id=pid)
            pl = B.plan(m, spec)
            if pl is None or not pl["cams"]:
                continue
            if MODE == "equal" and VRUNS:
                # lower runner speeds narrow the X (v_run) vs Y (creep) travel gap; new pair id per speed
                for vr in VRUNS:
                    sp2 = dict(spec, v_run=vr, pair_id=f"{pid}_eq{str(vr).replace('.', 'p')}")
                    pl2 = B.plan(m, sp2)
                    if pl2 is None or not pl2["cams"] or os.path.exists(os.path.join(out, sp2["pair_id"] + "_tx")):
                        continue
                    r2 = equal_try(world, bp, sp2, pl2, out, town)
                    print(json.dumps(dict(pair_id=sp2["pair_id"], **{k: v for k, v in r2.items() if k != "tried"},
                                          tried=[{k: t.get(k) for k in ("delay", "dtravel", "dpos", "dyaw", "why")} for t in r2.get("tried", [])])), flush=True)
                    if r2.get("cases"):
                        done += 1
                        break
                continue
            if MODE == "equal":
                rec.update(equal_try(world, bp, spec, pl, out, town))
                done += bool(rec.get("cases"))
                rec["secs"] = round(time.time() - t0, 1)
                print(json.dumps(rec), flush=True); log.write(json.dumps(rec) + "\n"); log.flush()
                continue
            base = {}
            for V in ("X", "Y"):
                r = run_obs(world, bp, spec, pl["spawns"], pl["cams"][0], V, None)
                if not r["ok"]:
                    break
                base[V] = r
            if len(base) < 2:
                rec["why"] = "baseline run failed"; print(json.dumps(rec), flush=True); log.write(json.dumps(rec) + "\n"); continue
            cands = chain_candidates(base, m) if MODE == "chain" else candidates(base)
            rec["n_cands"] = len(cands)
            why = "no clear van placement"
            for cand in cands[:3]:
                cand["z"] = ground_z(world, cand["x"], cand["y"], pl["z0"])
                # camera: keep the van in frame too
                must = []
                for V in ("X", "Y"):
                    for L in "AB":
                        p = base[V]["pre"][L]; must += B.car_box(p["x"], p["y"], p["yaw"])
                        p = base[V]["rest"][L]; must += [(p["x"], p["y"])]
                c = pl["center"]
                must += [(c[0] + dx, c[1] + dy) for dx in (-7, 7) for dy in (-7, 7)] + (van_box(cand) if MODE != "chain" else
                                                                                   B.car_box(cand["pre_xy"][0], cand["pre_xy"][1], cand["yaw"]))
                cams = B.choose_cameras(c, pl["z0"], must)
                if not cams:
                    why = "van not framable"; continue
                for cam_tf in cams:
                    pl["cam_tf"] = cam_tf
                    runs, why, retry = {}, None, False
                    for V in ("X", "Y"):
                        try:
                            r = run_obs(world, bp, spec, pl["spawns"], cam_tf, V, cand)
                        except RuntimeError as e:
                            why = f"{V}: {e}"; break
                        if not r["ok"]:
                            why = f"{V}: {r['why']}"; break
                        bad = B.check(pl, r)
                        if bad:
                            why, retry = f"{V}: {bad[0]}", bad[1]; break
                        runs[V] = r
                    if not retry:
                        break
                if why:
                    continue
                V, L, oth = cand["variant"], cand["car"], "Y" if cand["variant"] == "X" else "X"
                ft = runs[V].get("obs_first_tick")
                shift = {v: {K: round(math.hypot(runs[v]["rest"][K]["x"] - base[v]["rest"][K]["x"],
                                                 runs[v]["rest"][K]["y"] - base[v]["rest"][K]["y"]), 2) for K in "AB"}
                         for v in ("X", "Y")}
                dpre = max(math.hypot(runs["X"]["pre"][K]["x"] - runs["Y"]["pre"][K]["x"],
                                      runs["X"]["pre"][K]["y"] - runs["Y"]["pre"][K]["y"]) for K in "AB")
                if ft is None:
                    why = "van never touched"; continue
                if ft < runs[V]["hit"]:
                    why = "van touched before car-car contact"; continue
                if runs[oth].get("obs_first_tick") is not None:
                    why = "van touched in both variants"; continue
                if shift[V][L] < MIN_SHIFT:
                    why = f"van did not change outcome ({shift[V][L]} m)"; continue
                if dpre > 0.3:
                    why = f"pre states differ {dpre:.2f} m"; continue
                ids = B.write_cases(out, spec, pl, runs, town, "heldout")
                Hg = B.ground_to_pixel_H(pl["cam_tf"], pl["z0"])
                for cid, meta, truth in ids:
                    d = os.path.join(out, cid)
                    ox, oy = cand.get("pre_xy") or (cand["x"], cand["y"])
                    uv = B.project(Hg, ox, oy)
                    meta["brake_delay_s"] = BRAKE_DELAY * B.DT
                    chain = MODE == "chain"
                    meta["hard_kind"] = "chain_third_car" if chain else "obstacle_van"
                    meta["obstacle"] = dict(kind="moving third car" if chain else "parked van",
                                            model=cand.get("model", OBS_MODEL), colour="black" if chain else "white",
                                            pose=dict(x=round(ox, 3), y=round(oy, 3), yaw=round(cand["yaw"], 2)),
                                            speed_mps=cand["moving"]["v"] if chain else 0.0,
                                            pixel=[round(uv[0], 1), round(uv[1], 1)],
                                            blocks_variant=V, blocks_car=L,
                                            rest_shift_vs_no_obstacle_m=shift,
                                            no_obstacle_rest={v: {K: B.xyy(base[v]["rest"][K]) for K in "AB"} for v in ("X", "Y")})
                    truth["obstacle_rest"] = {k: round(v, 3) for k, v in runs[meta["truth_variant"]]["obs_rest"].items()}
                    json.dump(meta, open(f"{d}/meta.json", "w"), indent=1)
                    json.dump(truth, open(f"{d}/truth.json", "w"), indent=1)
                rec.update(cases=[i[0] for i in ids], cand=cand, shift=shift, first_van_tick=ft, hit=runs[V]["hit"])
                done += 1
                break
            if why:
                rec["why"] = why
            rec["secs"] = round(time.time() - t0, 1)
            print(json.dumps(rec), flush=True)
            log.write(json.dumps(rec) + "\n"); log.flush()
    finally:
        for old in world.get_actors().filter("vehicle.*"):
            old.destroy()
        orig.synchronous_mode = False
        world.apply_settings(orig)


if __name__ == "__main__":
    main()
