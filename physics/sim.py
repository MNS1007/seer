"""Planar two-car crash sim: drive per story -> impulse-momentum contact -> slide to a stop.

World frame is CARLA's ground plane: x, y in metres, yaw in degrees rotating +x toward +y.
Body frame: +x forward, +y right (so 'right' side = local y > 0, same as stage_crash.side()).
Own code, numpy only. Ideas from PhysGen (rigid-body sim drives the motion) and the classic
impulse-momentum crash model (restitution + limited tangential friction at one contact point).

Story params per car: {"x","y","yaw","speed", "actions": [{"t0","t1","type","value"}],
  "mass", "length", "width"}  action types: speed (set m/s), brake (decel m/s^2),
  accel (m/s^2), yaw_rate (deg/s), steer_to (turn toward the other car at up to value deg/s,
  only once the gap is under "within" m). After first contact both drivers brake (post_brake).
"""
import math

import numpy as np

G = 9.81
DEFAULT_CAR = {"mass": 1600.0, "length": 4.6, "width": 2.0}


def _rot(yaw):
    c, s = math.cos(yaw), math.sin(yaw)
    return np.array([c, s]), np.array([-s, c])  # forward, right


def corners(p, yaw, L, W):
    f, r = _rot(yaw)
    return np.array([p + sf * L / 2 * f + sr * W / 2 * r for sf, sr in ((1, 1), (1, -1), (-1, -1), (-1, 1))])


def _sat(ca, cb, axes):
    """Smallest-overlap axis (normal) and depth; None if separated."""
    best = None
    for ax in axes:
        pa, pb = ca @ ax, cb @ ax
        o = min(pa.max(), pb.max()) - max(pa.min(), pb.min())
        if o <= 0:
            return None
        if best is None or o < best[1]:
            best = (ax, o)
    return best


def _inside(pts, p, yaw, L, W):
    f, r = _rot(yaw)
    d = pts - p
    return (np.abs(d @ f) <= L / 2 + 1e-6) & (np.abs(d @ r) <= W / 2 + 1e-6)


def side_of(p, yaw, L, W, q):
    """Which side of the car at (p, yaw) the world point q is on: front/rear/left/right."""
    f, r = _rot(yaw)
    lx, ly = (q - p) @ f / (L / 2), (q - p) @ r / (W / 2)
    return ("front" if lx > 0 else "rear") if abs(lx) > abs(ly) else ("right" if ly > 0 else "left")


def _cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


class Car:
    def __init__(self, spec):
        s = {**DEFAULT_CAR, **spec}
        self.p = np.array([s["x"], s["y"]], float)
        self.yaw = math.radians(s["yaw"])
        self.v = s["speed"] * _rot(self.yaw)[0]
        self.w = 0.0
        self.m, self.L, self.W = s["mass"], s["length"], s["width"]
        self.I = self.m * (self.L ** 2 + self.W ** 2) / 12
        self.actions = s.get("actions", [])

    def drive(self, t, dt, other=None):
        f, _ = _rot(self.yaw)
        sp = float(self.v @ f)
        for a in self.actions:
            if a["t0"] <= t < a["t1"]:
                k, val = a["type"], float(a["value"])
                if k == "speed":
                    sp = val
                elif k == "brake":
                    sp = max(0.0, sp - val * dt)
                elif k == "accel":
                    sp += val * dt
                elif k == "yaw_rate":
                    self.yaw += math.radians(val) * dt
                elif k == "steer_to" and other is not None:
                    d = other.p - self.p
                    if np.linalg.norm(d) < a.get("within", 1e9):
                        err = (math.atan2(d[1], d[0]) - self.yaw + math.pi) % (2 * math.pi) - math.pi
                        self.yaw += float(np.clip(err, -math.radians(val) * dt, math.radians(val) * dt))
        self.v = sp * _rot(self.yaw)[0]  # rolling: velocity follows heading
        self.w = 0.0

    def slide(self, mu, dt, yaw_k):
        s = np.linalg.norm(self.v)
        dv = mu * G * dt
        self.v = np.zeros(2) if s <= dv else self.v * (1 - dv / s)
        dw = mu * G * yaw_k * dt
        self.w = 0.0 if abs(self.w) <= dw else self.w - math.copysign(dw, self.w)

    def pose(self):
        return {"x": float(self.p[0]), "y": float(self.p[1]), "yaw": (math.degrees(self.yaw) + 180) % 360 - 180,
                "speed": float(np.linalg.norm(self.v))}


def simulate(A, B, e=0.2, mu=0.75, mu_c=0.5, yaw_k=1.2, dt=0.005, t_max=20.0, sample=0.05, post_brake=True):
    """Run one story. Returns contact info, impact sides, rest poses and a sampled trajectory."""
    cars = {"A": Car(A), "B": Car(B)}
    a, b = cars["A"], cars["B"]
    t, contact, traj, next_s = 0.0, None, [], 0.0
    while t < t_max:
        if t >= next_s - 1e-9:
            traj.append({"t": round(t, 3), "A": a.pose(), "B": b.pose()})
            next_s += sample
        for c, o in ((a, b), (b, a)):
            if contact and post_brake:
                c.slide(mu, dt, yaw_k)
            else:
                c.drive(t, dt, o)
        for c in cars.values():
            c.p = c.p + c.v * dt
            c.yaw += c.w * dt
        ca, cb = corners(a.p, a.yaw, a.L, a.W), corners(b.p, b.yaw, b.L, b.W)
        hit = _sat(ca, cb, [*_rot(a.yaw), *_rot(b.yaw)])
        if hit:
            n, depth = hit
            if (b.p - a.p) @ n < 0:
                n = -n  # normal points A -> B
            pts = np.vstack([cb[_inside(cb, a.p, a.yaw, a.L, a.W)], ca[_inside(ca, b.p, b.yaw, b.L, b.W)]])
            q = pts.mean(0) if len(pts) else (a.p + b.p) / 2
            ra, rb = q - a.p, q - b.p
            vrel = (b.v + b.w * np.array([-rb[1], rb[0]])) - (a.v + a.w * np.array([-ra[1], ra[0]]))
            vn = vrel @ n
            if vn < 0:  # approaching
                if contact is None:
                    contact = {"t": round(t, 3), "point": q.tolist(), "normal": n.tolist(), "closing_mps": float(-vn),
                               "sides": {"A": side_of(a.p, a.yaw, a.L, a.W, q), "B": side_of(b.p, b.yaw, b.L, b.W, q)},
                               "pre": {"A": a.pose(), "B": b.pose()}}
                tan = np.array([-n[1], n[0]])
                for d, cof in ((n, 1 + e), (tan, 1.0)):
                    k = 1 / a.m + 1 / b.m + _cross(ra, d) ** 2 / a.I + _cross(rb, d) ** 2 / b.I
                    j = -cof * (vrel @ d) / k
                    if d is tan:
                        j = float(np.clip(j, -mu_c * jn, mu_c * jn))
                    else:
                        jn = j
                    a.v -= j * d / a.m; a.w -= _cross(ra, j * d) / a.I
                    b.v += j * d / b.m; b.w += _cross(rb, j * d) / b.I
                    vrel = (b.v + b.w * np.array([-rb[1], rb[0]])) - (a.v + a.w * np.array([-ra[1], ra[0]]))
                if contact.get("post") is None:
                    contact["post"] = {"A": {**a.pose(), "w_dps": math.degrees(a.w)}, "B": {**b.pose(), "w_dps": math.degrees(b.w)}}
            a.p -= n * depth / 2; b.p += n * depth / 2
        t += dt
        if contact and t - contact["t"] > 0.2 and all(np.linalg.norm(c.v) < 0.02 and abs(c.w) < 0.02 for c in cars.values()):
            break
        if not contact and not post_brake and t > t_max:
            break
    traj.append({"t": round(t, 3), "A": a.pose(), "B": b.pose()})
    rest = {"A": a.pose(), "B": b.pose()}
    yaw_change = None
    if contact:
        yaw_change = {k: (rest[k]["yaw"] - contact["pre"][k]["yaw"] + 180) % 360 - 180 for k in "AB"}
    return {"contact": contact, "rest": rest, "yaw_change_deg": yaw_change, "t_end": round(t, 3), "traj": traj,
            "params": {"e": e, "mu": mu, "mu_c": mu_c, "yaw_k": yaw_k}}


if __name__ == "__main__":
    import json
    # quick T-bone: A eastbound 12 m/s, B northbound 9 m/s arriving together
    out = simulate({"x": -30, "y": 0, "yaw": 0, "speed": 12}, {"x": 0, "y": 22.5, "yaw": -90, "speed": 9})
    print(json.dumps({k: out[k] for k in ("contact", "rest", "yaw_change_deg", "t_end")}, indent=1))
