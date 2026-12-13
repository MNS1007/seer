# stage_crash.py -- run ON the Linux VM next to the CARLA server (pip install carla==0.9.16).
# Unverified tonight: written from the CARLA 0.9.x Python API; smoke-test before relying on it.
import carla, math, json, sys, random, os
KIND = sys.argv[1] if len(sys.argv) > 1 else "tbone"   # tbone | rearend | leftturn
SEED = int(sys.argv[2]) if len(sys.argv) > 2 else 0
OUT = f"out/{KIND}_{SEED}"; os.makedirs(OUT, exist_ok=True); random.seed(SEED)
DT = 0.05
client = carla.Client("localhost", 2000); client.set_timeout(60)
MAP = os.environ.get("MAP", "Town10HD_Opt"); JUNC = int(os.environ.get("JUNC", 0))
world = client.get_world()
if not world.get_map().name.endswith(MAP):  # reloading kills other clients' sensors: restart live_view after
    world = client.load_world(MAP)
s = world.get_settings(); s.synchronous_mode = True; s.fixed_delta_seconds = DT
s.substepping = True; s.max_substep_delta_time = 0.01; s.max_substeps = 10
world.apply_settings(s)
def _restore():
    s.synchronous_mode = False; world.apply_settings(s)
import atexit; atexit.register(_restore)  # never leave the server stuck in sync mode
m = world.get_map(); bp = world.get_blueprint_library()
for old in world.get_actors().filter("vehicle.*"): old.destroy()  # clear wrecks kept by earlier runs (KEEP=1)
world.tick()

def yaw(w): return w.transform.rotation.yaw % 360
def angdiff(a, b): d = abs(a - b) % 360; return min(d, 360 - d)

# pick a junction with two entry lanes at ~90 deg (tbone/leftturn) or reuse one lane (rearend)
juncs = {}
for w in m.generate_waypoints(2.0):
    if w.is_junction: juncs[w.get_junction().id] = w.get_junction()
pairs, skip = None, JUNC  # JUNC=n skips the first n matching junctions
for j in juncs.values():
    ents = [e for e, x in j.get_waypoints(carla.LaneType.Driving)]
    for a in ents:
        for b in ents:
            d = angdiff(yaw(a), yaw(b))
            if KIND == "tbone" and 80 < d < 100: pairs = (j, a, b)
            if KIND == "leftturn" and d > 170: pairs = (j, a, b)
            if KIND == "rearend": pairs = (j, a, a)
            if pairs: break
        if pairs: break
    if pairs and skip > 0: pairs, skip = None, skip - 1; continue
    if pairs: break
j, ea, eb = pairs
c = j.bounding_box.location
vA = random.uniform(11, 14); vB = random.uniform(8, 11)          # m/s (~40-50, ~30-40 km/h)
dA = 30.0; dB = dA * vB / vA if KIND != "rearend" else dA - 12.0 # same arrival time at conflict area
def spawn(entry, back, model):
    t = entry.previous(back)[0].transform; t.location.z += 0.5
    return world.spawn_actor(bp.find(model), t)
A = spawn(ea, dA, "vehicle.tesla.model3")
B = spawn(eb, dB, "vehicle.audi.tt")
if KIND == "rearend": vA, vB = 13.0, 3.0                          # A hits slow B from behind
else:
    # time both cars to the point where their straight-line paths cross, not the junction entry
    # actor transforms read as zero until the first tick in sync mode: use the spawn waypoints
    ta, tb = ea.previous(dA)[0].transform, eb.previous(dB)[0].transform
    pa, pb = ta.location, tb.location
    fa, fb = ta.get_forward_vector(), tb.get_forward_vector()
    den = fa.x * fb.y - fa.y * fb.x
    sA = sB = float("nan")
    if abs(den) > 1e-3:
        sA = ((pb.x - pa.x) * fb.y - (pb.y - pa.y) * fb.x) / den
        sB = ((pb.x - pa.x) * fa.y - (pb.y - pa.y) * fa.x) / den
        if sA > 0 and sB > 0:
            vB = min(16.0, max(5.0, vA * sB / sA))
            vA = vB * sA / sB
    print(f"crossing: sA={sA:.1f} sB={sB:.1f} vA={vA:.1f} vB={vB:.1f}", file=sys.stderr)

# fixed CCTV-style camera: 10 m high, 25 m from junction centre, looking down 30 deg
cam_bp = bp.find("sensor.camera.rgb")
cam_bp.set_attribute("image_size_x", "1248"); cam_bp.set_attribute("image_size_y", "704"); cam_bp.set_attribute("fov", "90")
# camera: high and close over the junction, looking down steeply, framed on the crossing
CAM_BACK, CAM_Z, CAM_PITCH = float(os.environ.get("CAM_BACK", 14)), float(os.environ.get("CAM_Z", 18)), float(os.environ.get("CAM_PITCH", -55))
cam_tf = carla.Transform(carla.Location(c.x - CAM_BACK, c.y, c.z + CAM_Z), carla.Rotation(pitch=CAM_PITCH, yaw=0))
cam = world.spawn_actor(cam_bp, cam_tf)
world.get_spectator().set_transform(cam_tf)  # live_view.py follows the spectator
frames = {}
cam.listen(lambda img: frames.__setitem__(img.frame, img))

events = []
def on_hit(ev, who):
    n = ev.normal_impulse
    events.append(dict(frame=ev.frame, who=who, other=ev.other_actor.type_id,
                       impulse=[n.x, n.y, n.z], loc=[ev.transform.location.x, ev.transform.location.y]))
sens = []
for who, v in (("A", A), ("B", B)):
    cs = world.spawn_actor(bp.find("sensor.other.collision"), carla.Transform(), attach_to=v)
    cs.listen(lambda ev, who=who: on_hit(ev, who)); sens.append(cs)

def fwd(v, speed):
    f = v.get_transform().get_forward_vector()
    v.set_target_velocity(carla.Vector3D(f.x * speed, f.y * speed, 0))
def pose(v):
    t = v.get_transform(); vel = v.get_velocity()
    return dict(x=t.location.x, y=t.location.y, z=t.location.z, yaw=t.rotation.yaw,
                roll=t.rotation.roll, pitch=t.rotation.pitch,
                speed=math.sqrt(vel.x**2 + vel.y**2 + vel.z**2))
def side(v, p):  # which side of vehicle v the world point p is on
    inv = v.get_transform().get_inverse_matrix()
    lx = inv[0][0]*p[0] + inv[0][1]*p[1] + inv[0][3]; ly = inv[1][0]*p[0] + inv[1][1]*p[1] + inv[1][3]
    return ("front" if lx > 0 else "rear") if abs(lx) > abs(ly) else ("right" if ly > 0 else "left")

log, hit_frame, still = [], None, 0
for i in range(int(40 / DT)):
    if hit_frame is None:            # pre-impact: hold commanded speeds (drivers' "story")
        fwd(A, vA); fwd(B, vB)
    else:                            # post-impact: drivers brake hard
        for v in (A, B): v.apply_control(carla.VehicleControl(throttle=0, brake=1.0, hand_brake=True))
    fr = world.tick()
    log.append(dict(frame=fr, t=i * DT, A=pose(A), B=pose(B)))
    if hit_frame is None and any(e["other"].startswith("vehicle") for e in events):
        events[:] = [e for e in events if e["other"].startswith("vehicle")] + [e for e in events if not e["other"].startswith("vehicle")]
        hit_frame = fr
        ia = side(A, events[0]["loc"]); ib = side(B, events[0]["loc"])
    if hit_frame and log[-1]["A"]["speed"] < 0.1 and log[-1]["B"]["speed"] < 0.1: still += 1
    else: still = 0
    if still > int(2 / DT): break    # both at rest for 2 s

world.tick()
pre = hit_frame - int(float(os.environ.get("PRE_S", 2.5)) / DT) if hit_frame else log[0]["frame"]
for name, fr in (("pre_crash", pre), ("at_rest", log[-1]["frame"])):
    k = min(frames, key=lambda f: abs(f - fr)); frames[k].save_to_disk(f"{OUT}/{name}.png")
for fr, img in sorted(frames.items()): img.save_to_disk(f"{OUT}/frames/{fr:08d}.png")
gt = dict(kind=KIND, seed=SEED, vA=vA, vB=vB, hit_frame=hit_frame,
          impact_side=dict(A=ia, B=ib) if hit_frame else None, events=events[:10],
          rest=dict(A=log[-1]["A"], B=log[-1]["B"]), camera=dict(x=cam_tf.location.x, y=cam_tf.location.y,
          z=cam_tf.location.z, pitch=CAM_PITCH, yaw=0, fov=90), flagged=any(abs(p[k]["roll"]) > 45 or p[k]["z"] > 3 for p in log for k in "AB"))
json.dump(dict(gt=gt, log=log), open(f"{OUT}/ground_truth.json", "w"))
print(json.dumps(gt, indent=1))
for a in sens + [cam]: a.destroy()
if os.environ.get("KEEP") != "1":  # KEEP=1 leaves the wreck in place for the live view
    A.destroy(); B.destroy()
s.synchronous_mode = False; world.apply_settings(s)
