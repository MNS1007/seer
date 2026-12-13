"""Seer ground-truth dataset factory. Runs ON the VM next to the CARLA server.

  python3 build_dataset.py [N_PAIRS] [OUT_DIR]       # default 8 pairs -> 16 cases, ~/seer_data
  ONLY=tbone,leftturn  SKIP=pair_id,...  START=k     # optional filters

Each scenario pair (see scenarios.py) is simulated twice from the same spawn state: variant X and
variant Y. The frame at tick SETTLE is the shared pre-crash frame. Both runs must end in car-car
contact with both cars in frame; the pair then yields two cases (truth X, truth Y) written per the
Seer data contract. Never calls load_world: it uses whatever map is loaded.
"""
import json
import math
import os
import queue
import subprocess
import sys
import time

import carla
import numpy as np
from PIL import Image

import scenarios as S

DT = 0.05
SETTLE = 10                 # ticks before the pre-crash frame
PRE_T = float(os.environ.get("PRE_T", 2.5))   # nominal seconds from pre-crash frame to contact
W, H, FOV = 1248, 704, 90.0
MAX_PRE = 8.0               # s without contact -> fail
MAX_POST = 12.0             # s after contact -> stop
MODELS = {"A": ("vehicle.tesla.model3", "0,40,255"), "B": ("vehicle.audi.tt", "255,10,10")}


# ---------------------------------------------------------------- camera maths
def K():
    f = W / (2 * math.tan(math.radians(FOV) / 2))
    return f, W / 2.0, H / 2.0


def ground_to_pixel_H(cam_tf, z0):
    """3x3 H with [u,v,1] ~ H @ [x,y,1] for world points on plane z=z0 (CARLA world x,y)."""
    M = np.array(cam_tf.get_inverse_matrix())
    f, cx, cy = K()
    r = [np.array([M[i][0], M[i][1], M[i][2] * z0 + M[i][3]]) for i in range(3)]  # cam x(fwd), y(right), z(up)
    return np.stack([cx * r[0] + f * r[1], cy * r[0] - f * r[2], r[0]])


def project(Hg, x, y):
    p = Hg @ np.array([x, y, 1.0])
    if p[2] <= 1e-6:
        return None
    return p[0] / p[2], p[1] / p[2]


def cam_transform(c, z, yaw, pitch=-62.0):
    back = z / math.tan(math.radians(-pitch))
    return carla.Transform(carla.Location(c[0] - back * math.cos(math.radians(yaw)),
                                          c[1] - back * math.sin(math.radians(yaw)), c[2] + z),
                           carla.Rotation(pitch=pitch, yaw=yaw))


def inside(Hg, pts, margin):
    for x, y in pts:
        p = project(Hg, x, y)
        if p is None or not (margin <= p[0] <= W - margin and margin <= p[1] <= H - margin):
            return False
    return True


def car_box(x, y, yaw, L=2.4, Wd=1.1):
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    return [(x + c * a - s * b, y + s * a + c * b) for a in (-L, L) for b in (-Wd, Wd)]


def choose_cameras(c, z0, must, n=4):
    """Up to n framings (lowest height first, one per yaw) that keep `must` in frame."""
    out, yaws = [], set()
    for z in (14.0, 16.0, 18.0, 21.0, 24.0, 28.0):
        for yaw in (0, 90, 180, 270, 45, 135, 225, 315):
            if yaw in yaws:
                continue
            tf = cam_transform(c, z, yaw)
            if inside(ground_to_pixel_H(tf, z0), must, 50):
                out.append(tf); yaws.add(yaw)
    return out[:n]


def colour_px(frame, Hg, x, y, L, r=70):
    """Car-colour pixel count in a window around the projected car centre (occlusion check)."""
    p = project(Hg, x, y)
    if p is None:
        return 0
    u, v = int(p[0]), int(p[1])
    win = frame[max(0, v - r):v + r, max(0, u - r):u + r].astype(int)
    R, G, B = win[..., 0], win[..., 1], win[..., 2]
    m = (B > 90) & (B > R + 50) & (B > G + 30) if L == "A" else (R > 110) & (R > G + 60) & (R > B + 40)
    return int(m.sum())


# ---------------------------------------------------------------- control
def lookahead(path, S_, idx, pos, L):
    best, bi = 1e9, idx
    for i in range(max(0, idx - 5), min(len(path), idx + 40)):
        d = (path[i][0] - pos[0]) ** 2 + (path[i][1] - pos[1]) ** 2
        if d < best:
            best, bi = d, i
    j = bi
    while j < len(path) - 1 and S_[j] - S_[bi] < L:
        j += 1
    return bi, path[j]


class Driver:
    def __init__(self, actor, path, speed, max_dev):
        self.a, self.path, self.S = actor, path, S.arclen(path)
        self.idx, self.v, self.target_v = 0, speed, speed
        self.mode, self.prey, self.max_dev, self.decel = "path", None, max_dev, 4.0

    def step(self, pos, yaw):
        # speed ramp
        if self.v > self.target_v:
            self.v = max(self.target_v, self.v - self.decel * DT)
        self.idx, la = lookahead(self.path, self.S, self.idx, pos, 4.0 + 0.4 * self.v)
        lane_yaw = math.degrees(math.atan2(la[1] - pos[1], la[0] - pos[0]))
        want = lane_yaw
        if self.mode == "pursue":
            pl = self.prey.get_location()
            py = math.degrees(math.atan2(pl.y - pos[1], pl.x - pos[0]))
            want = lane_yaw + max(-self.max_dev, min(self.max_dev, S.wrap(py - lane_yaw)))
        e = S.wrap(want - yaw)
        rate = max(-80.0, min(80.0, 4.0 * e))
        self.a.set_target_angular_velocity(carla.Vector3D(0, 0, rate))
        f = math.radians(yaw)
        self.a.set_target_velocity(carla.Vector3D(self.v * math.cos(f), self.v * math.sin(f), 0))


# ---------------------------------------------------------------- one episode
def pose(v):
    t, vel = v.get_transform(), v.get_velocity()
    return dict(x=t.location.x, y=t.location.y, z=t.location.z, yaw=t.rotation.yaw, roll=t.rotation.roll,
                pitch=t.rotation.pitch, speed=math.sqrt(vel.x ** 2 + vel.y ** 2 + vel.z ** 2))


def side_of(me, other):
    """Side of car `me` that faces car `other` at the contact tick (body frame, bbox-normalised)."""
    inv = np.array(me.get_transform().get_inverse_matrix())
    o = other.get_location()
    lx, ly = (inv @ np.array([o.x, o.y, o.z, 1.0]))[:2]
    ext = me.bounding_box.extent
    if abs(lx) / ext.x > abs(ly) / ext.y:
        return "front" if lx > 0 else "rear"
    return "right" if ly > 0 else "left"


def run_episode(world, bp, spec, spawns, cam_tf, variant):
    for old in world.get_actors().filter("vehicle.*"):
        old.destroy()
    world.tick()
    actors, cars = [], {}
    try:
        for L in "AB":
            b = bp.find(MODELS[L][0])
            b.set_attribute("color", MODELS[L][1])
            b.set_attribute("role_name", L)
            x, y, z, yaw = spawns[L]
            car = world.try_spawn_actor(b, carla.Transform(carla.Location(x, y, z + 0.3), carla.Rotation(yaw=yaw)))
            if car is None:
                return dict(ok=False, why=f"spawn {L} failed")
            cars[L] = car
            actors.append(car)
        cb = bp.find("sensor.camera.rgb")
        cb.set_attribute("image_size_x", str(W)); cb.set_attribute("image_size_y", str(H)); cb.set_attribute("fov", str(FOV))
        cam = world.spawn_actor(cb, cam_tf); actors.append(cam)
        world.get_spectator().set_transform(cam_tf)
        q = queue.Queue()
        cam.listen(q.put)
        events = []
        for L in "AB":
            cs = world.spawn_actor(bp.find("sensor.other.collision"), carla.Transform(), attach_to=cars[L])
            cs.listen(lambda ev, L=L: events.append((ev.frame, L, ev.other_actor.type_id)))
            actors.append(cs)
        R, O = spec["runner"], "B" if spec["runner"] == "A" else "A"
        kind = spec["kind"]
        dev = 22.0 if kind == "sideswipe" else 60.0
        drv = {O: Driver(cars[O], spec["path_main"], spec["v_main"], dev),
               R: Driver(cars[R], spec["path_run"], spec["v_run"], dev)}
        frames, log, hit, sides, still = [], [], None, None, 0
        t0 = world.tick()
        while q.qsize():
            q.get()
        tick = 0
        while True:
            P = {L: pose(cars[L]) for L in "AB"}
            if hit is None:
                if tick >= SETTLE:   # divergence starts after the shared pre-crash frame
                    td = (tick - SETTLE) * DT
                    if variant == "X":
                        if kind == "sideswipe" and td > 0.4:
                            drv[R].mode, drv[R].prey = "pursue", cars[O]
                    else:
                        if kind == "sideswipe":
                            if td > 0.4:
                                drv[O].mode, drv[O].prey = "pursue", cars[R]
                        else:
                            drv[R].target_v = S.CREEP
                            gap = math.hypot(P[R]["x"] - P[O]["x"], P[R]["y"] - P[O]["y"])
                            if gap < 16.0:
                                drv[O].mode, drv[O].prey = "pursue", cars[R]
                for L in "AB":
                    drv[L].step((P[L]["x"], P[L]["y"]), P[L]["yaw"])
            fr = world.tick()
            img = q.get(timeout=10)
            while img.frame < fr:
                img = q.get(timeout=10)
            if tick >= SETTLE:
                a = np.frombuffer(img.raw_data, dtype=np.uint8).reshape(H, W, 4)[:, :, 2::-1].copy()
                frames.append(a)
            log.append(dict(tick=tick, t=round(tick * DT, 3), A=pose(cars["A"]), B=pose(cars["B"])))
            if hit is None and any(e[2].startswith("vehicle") for e in events):
                hit = tick
                sides = {L: side_of(cars[L], cars["B" if L == "A" else "A"]) for L in "AB"}
                for L in "AB":
                    cars[L].apply_control(carla.VehicleControl(throttle=0.0, brake=1.0, hand_brake=True))
            tick += 1
            if hit is None and (tick - SETTLE) * DT > MAX_PRE:
                return dict(ok=False, why="no car-car contact", log=log)
            if hit is not None:
                still = still + 1 if log[-1]["A"]["speed"] < 0.15 and log[-1]["B"]["speed"] < 0.15 else 0
                if still > int(1.0 / DT) or (tick - hit) * DT > MAX_POST:
                    break
        flagged = any(abs(p[L]["roll"]) > 45 or abs(p[L]["pitch"]) > 45 for p in log for L in "AB")
        return dict(ok=True, frames=frames, log=log, hit=hit, sides=sides, flagged=flagged,
                    rest={L: log[-1][L] for L in "AB"}, pre={L: log[SETTLE][L] for L in "AB"},
                    speeds_at_hit={L: log[hit - 1][L]["speed"] for L in "AB"})
    finally:
        for a in reversed(actors):
            try:
                if a.type_id.startswith("sensor"):
                    a.stop()
                a.destroy()
            except RuntimeError:
                pass


# ---------------------------------------------------------------- spawn plan
def plan(m, spec):
    R, O = spec["runner"], "B" if spec["runner"] == "A" else "A"
    lead = PRE_T + SETTLE * DT
    pm, pr = spec["path_main"], spec["path_run"]
    if spec["kind"] == "sideswipe":
        s0 = 45.0 - spec["v_main"] * SETTLE * DT - 10.0
        a = S.point_at(pm, s0)
        b = S.point_at(pr, s0 + 1.5)
        c2 = S.point_at(pm, s0 + spec["v_main"] * (SETTLE * DT + 2.0))
        cx, cy = c2[0], c2[1]
        ahead = S.point_at(pm, s0 + spec["v_main"] * (SETTLE * DT + 3.5))
        extra = [(ahead[0], ahead[1])]
    else:
        cr = S.crossing(pm, pr)
        sM, sR = cr
        if sM - spec["v_main"] * lead < 1 or sR - spec["v_run"] * lead < 1:
            return None
        a = S.point_at(pm, sM - spec["v_main"] * lead)
        b = S.point_at(pr, sR - spec["v_run"] * lead)
        cx, cy, _ = S.point_at(pm, sM)
        extra = []
    z0 = m.get_waypoint(carla.Location(cx, cy, 0.0)).transform.location.z
    spawns = {}
    for L, p in ((O, a), (R, b)):
        z = m.get_waypoint(carla.Location(p[0], p[1], 0.0)).transform.location.z
        spawns[L] = (p[0], p[1], z, p[2])
    # pre-crash positions (after SETTLE ticks of driving)
    pre_m = S.point_at(pm, (sM if spec["kind"] != "sideswipe" else s0) - (spec["v_main"] * PRE_T if spec["kind"] != "sideswipe" else -spec["v_main"] * SETTLE * DT))
    pre_r = S.point_at(pr, (sR if spec["kind"] != "sideswipe" else s0 + 1.5) - (spec["v_run"] * PRE_T if spec["kind"] != "sideswipe" else -spec["v_run"] * SETTLE * DT))
    must = car_box(*pre_m) + car_box(*pre_r) + extra
    must += [(cx + dx, cy + dy) for dx in (-7, 7) for dy in (-7, 7)]
    cams = choose_cameras((cx, cy, z0), z0, must)
    return dict(spawns=spawns, cams=cams, cam_tf=cams[0] if cams else None, center=(cx, cy, z0), z0=z0)


# ---------------------------------------------------------------- writing
def save_png(a, path):
    Image.fromarray(a).save(path)


def write_clip(frames, path):
    p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                          "-s", f"{W}x{H}", "-r", str(int(1 / DT)), "-i", "-", "-c:v", "libx264",
                          "-pix_fmt", "yuv420p", "-crf", "20", path], stdin=subprocess.PIPE)
    for f in frames:
        p.stdin.write(f.tobytes())
    p.stdin.close()
    p.wait()


def xyy(p):
    return dict(x=round(p["x"], 3), y=round(p["y"], 3), yaw=round(p["yaw"], 2))


def write_cases(out, spec, pl, runs, town, split):
    R, O = spec["runner"], "B" if spec["runner"] == "A" else "A"
    Hg = ground_to_pixel_H(pl["cam_tf"], pl["z0"])
    p2g = np.linalg.inv(Hg); p2g = p2g / p2g[2, 2]
    sep_d = {L: math.hypot(runs["X"]["rest"][L]["x"] - runs["Y"]["rest"][L]["x"],
                           runs["X"]["rest"][L]["y"] - runs["Y"]["rest"][L]["y"]) for L in "AB"}
    texts = S.stories(spec["kind"], R, spec["v_main"], spec["v_run"])
    ids = []
    for truth in ("X", "Y"):
        false = "Y" if truth == "X" else "X"
        t, f = runs[truth], runs[false]
        true_story = O if truth == "X" else R
        cid = f"{spec['pair_id']}_t{truth.lower()}"
        d = os.path.join(out, cid)
        os.makedirs(d, exist_ok=True)
        save_png(t["frames"][0], f"{d}/pre_crash.png")
        save_png(t["frames"][-1], f"{d}/aftermath.png")
        save_png(f["frames"][-1], f"{d}/false_aftermath.png")
        write_clip(t["frames"], f"{d}/clip.mp4")
        for L in "AB":
            open(f"{d}/story_{L}.txt", "w").write(texts[L] + "\n")
        ct = pl["cam_tf"]
        meta = dict(case_id=cid, crash_type=spec["kind"], true_story=true_story, map=town,
                    junction=spec["junction"], separable=bool(max(sep_d.values()) > 3.0),
                    cars={L: dict(model=MODELS[L][0], colour="blue" if L == "A" else "red") for L in "AB"},
                    camera=dict(x=ct.location.x, y=ct.location.y, z=ct.location.z, pitch=ct.rotation.pitch,
                                yaw=ct.rotation.yaw, fov=FOV, width=W, height=H),
                    pair_id=spec["pair_id"], split=split, runner=R, truth_variant=truth,
                    claims={O: "X", R: "Y"}, rest_shift_m={L: round(v, 2) for L, v in sep_d.items()})
        truth_j = dict(hit_frame=t["hit"] - SETTLE, hit_t_s=round((t["hit"] - SETTLE) * DT, 3), fps=int(1 / DT),
                       impact_side=t["sides"], speeds_mps={L: round(v, 2) for L, v in t["speeds_at_hit"].items()},
                       rest={L: xyy(t["rest"][L]) for L in "AB"},
                       false_rest={L: xyy(f["rest"][L]) for L in "AB"},
                       false_hit_frame=f["hit"] - SETTLE, false_impact_side=f["sides"],
                       pre={L: dict(xyy(t["pre"][L]), speed=round(t["pre"][L]["speed"], 2)) for L in "AB"},
                       pixel_to_ground=p2g.tolist(), ground_z=pl["z0"],
                       spec=dict(kind=spec["kind"], runner=R, v_main=spec["v_main"], v_run=spec["v_run"],
                                 creep=S.CREEP, pre_t=PRE_T),
                       track={L: [[round(r["t"] - SETTLE * DT, 2), round(r[L]["x"], 2), round(r[L]["y"], 2),
                                   round(r[L]["yaw"], 1)] for r in t["log"][SETTLE::2]] for L in "AB"})
        json.dump(meta, open(f"{d}/meta.json", "w"), indent=1)
        json.dump(truth_j, open(f"{d}/truth.json", "w"), indent=1)
        ids.append((cid, meta, truth_j))
    return ids


MIN_PX = int(os.environ.get("MIN_PX", 400))


def check(pl, run):
    """None if usable, else (reason, camera_dependent)."""
    Hg = ground_to_pixel_H(pl["cam_tf"], pl["z0"])
    if run["flagged"]:
        return "car rolled", False
    for key, fr in (("pre", run["frames"][0]), ("rest", run["frames"][-1])):
        pts = [(run[key][L]["x"], run[key][L]["y"]) for L in "AB"]
        if not inside(Hg, pts, 40):
            return f"{key} out of frame", True
        px = {L: colour_px(fr, Hg, run[key][L]["x"], run[key][L]["y"], L) for L in "AB"}
        run.setdefault("px", {})[key] = px
        if min(px.values()) < MIN_PX:
            return f"{key} car hidden {px}", True
    return None


def main():
    n_pairs = int(sys.argv[1]) if len(sys.argv) > 1 else 8
    out = os.path.expanduser(sys.argv[2] if len(sys.argv) > 2 else "~/seer_data/cases")
    os.makedirs(out, exist_ok=True)
    only = set(os.environ.get("ONLY", "tbone,leftturn,sideswipe").split(","))
    skip = set(filter(None, os.environ.get("SKIP", "").split(",")))
    n_dev = int(os.environ.get("N_DEV_PAIRS", 2))
    client = carla.Client("localhost", 2000); client.set_timeout(60)
    world = client.get_world()
    town = world.get_map().name.split("/")[-1]
    try:
        world.unload_map_layer(carla.MapLayer.ParkedVehicles)
    except RuntimeError:
        pass
    s = world.get_settings(); orig = world.get_settings()
    s.synchronous_mode = True; s.fixed_delta_seconds = DT
    s.substepping = True; s.max_substep_delta_time = 0.01; s.max_substeps = 10
    world.apply_settings(s)
    log = open(os.path.join(out, "..", "build_log.jsonl"), "a")
    try:
        m, bp = world.get_map(), world.get_blueprint_library()
        specs = [x for x in S.matrix(m, town="t10" if "Town10" in town else town.lower())
                 if x["kind"] in only and x["pair_id"] not in skip]
        print(f"{len(specs)} candidate pairs", flush=True)
        done = 0
        for spec in specs[int(os.environ.get("START", 0)):]:
            if done >= n_pairs:
                break
            if os.path.exists(os.path.join(out, spec["pair_id"] + "_tx")):
                print("exists", spec["pair_id"]); done += 1; continue
            t0 = time.time()
            pl = plan(m, spec)
            rec = dict(pair_id=spec["pair_id"], kind=spec["kind"])
            if pl is None or pl["cam_tf"] is None:
                rec["why"] = "no plan/camera"; print(rec, flush=True); log.write(json.dumps(rec) + "\n"); continue
            for cam_tf in pl["cams"]:
                pl["cam_tf"] = cam_tf
                runs, why, retry = {}, None, False
                for v in ("X", "Y"):
                    r = run_episode(world, bp, spec, pl["spawns"], cam_tf, v)
                    if not r["ok"]:
                        why = f"{v}: {r['why']}"; break
                    bad = check(pl, r)
                    if bad:
                        why, retry = f"{v}: {bad[0]}", bad[1]; break
                    runs[v] = r
                if not retry:
                    break
                print(json.dumps(dict(pair_id=spec["pair_id"], retry_camera=why)), flush=True)
            if not why:
                dpre = max(math.hypot(runs["X"]["pre"][L]["x"] - runs["Y"]["pre"][L]["x"],
                                      runs["X"]["pre"][L]["y"] - runs["Y"]["pre"][L]["y"]) for L in "AB")
                if dpre > 0.3:
                    why = f"pre states differ {dpre:.2f} m"
            if why:
                rec["why"] = why
            else:
                split = "dev" if done < n_dev else "heldout"
                ids = write_cases(out, spec, pl, runs, town, split)
                rec.update(cases=[i[0] for i in ids], px={v: runs[v]["px"] for v in runs}, separable=ids[0][1]["separable"],
                           shift=ids[0][1]["rest_shift_m"], sides_x=runs["X"]["sides"], sides_y=runs["Y"]["sides"])
                done += 1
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
