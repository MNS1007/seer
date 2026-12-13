"""Offline checks for the Seer engine (no Reactor or LLM calls).

  python3 -m pytest tests/test_engine.py -q      or      python3 tests/test_engine.py
Uses carla_out/tbone_4 (legacy synthetic case) and data/cases/* from the main repo when present.
"""
import json
import math
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from seer import captions, engine, env, judge, observe, reactor, stories  # noqa: E402

TBONE4 = env.MAIN_REPO / "carla_out" / "tbone_4"
CASES = sorted(p for p in (env.MAIN_REPO / "data" / "cases").glob("*") if (p / "truth.json").exists())


def _end(ax, ay, ah, bx, by, bh, **kw):
    return {"A": {"ground": [ax, ay], "heading_deg": ah}, "B": {"ground": [bx, by], "heading_deg": bh},
            "valid": True, "bucket": "scorable", **kw}


# ---------- observe ----------

def test_homography_matches_carla_projection():
    gt = json.loads((TBONE4 / "ground_truth.json").read_text())["gt"]
    H = observe.homography_from_camera(gt["camera"])
    # rest A projects to pixel ~(601, 571) in at_rest.png (checked by hand)
    x, y = observe.px_to_ground(H, 601.4, 571.1)
    assert math.dist((x, y), (gt["rest"]["A"]["x"], gt["rest"]["A"]["y"])) < 0.1


def test_synthetic_aftermath_vs_itself_is_zero():
    observe.set_profile("loose")
    try:
        H = observe.case_homography(TBONE4)
        s, a = observe.load_image(TBONE4 / "pre_crash.png"), observe.load_image(TBONE4 / "at_rest.png")
        ex = observe.distractor_mask(s, H, aftermath_img=a)
        ref = observe.observe_image(a, H, ex)
        assert ref["valid"], ref["counts"]
        assert judge.distance(ref, ref) < 1e-9
        gt = json.loads((TBONE4 / "ground_truth.json").read_text())["gt"]["rest"]
        for c in "AB":
            assert math.dist(ref[c]["ground"], (gt[c]["x"], gt[c]["y"])) < 1.0
    finally:
        observe.set_profile("default")


def test_real_cases_aftermath_poses():
    for case in CASES:
        c = engine.load_case(case)
        ex = observe.distractor_mask(observe.load_image(c["start"]), c["H"], pre=c["truth"].get("pre"))
        ref = observe.observe_image(observe.load_image(c["aftermath"]), c["H"], ex)
        assert ref["valid"], (case.name, ref["counts"])
        assert judge.distance(ref, ref) < 1e-9
        for car in "AB":
            r = c["truth"]["rest"][car]
            assert math.dist(ref[car]["ground"], (r["x"], r["y"])) < 1.5, (case.name, car)
        fa = c["dir"] / "false_aftermath.png"
        if fa.exists() and c["meta"].get("separable"):
            D = judge.distance(observe.observe_image(observe.load_image(fa), c["H"], ex), ref)
            # how far the false story's CARLA ending is from the truth; whether it clears delta is a
            # calibration question (seen: 1.8 to 13), so only check it is not identical
            print(f"     D(false_aftermath) {case.name} = {D:.2f}")
            assert D > 0.1, (case.name, D)


def test_carla_clip_ends_at_aftermath():
    for case in CASES[:1]:
        c = engine.load_case(case)
        if not (c["dir"] / "clip.mp4").exists():
            continue
        start = observe.load_image(c["start"])
        ex = observe.distractor_mask(start, c["H"], pre=c["truth"].get("pre"))
        ref = observe.observe_image(observe.load_image(c["aftermath"]), c["H"], ex)
        end = observe.observe_clip(c["dir"] / "clip.mp4", c["H"], start_img=start, exclude=ex)
        assert end["valid"] and judge.distance(end, ref) < 1.0


# ---------- captions ----------

STORY = {"cars": {"A": {"actions": [{"t0": 0, "t1": 2, "action": "pull_out", "value": 12}]},
                  "B": {"actions": [{"t0": 0, "t1": 6, "action": "cruise", "value": 25}]}}}
SCENE = {"description": "An overhead view of a junction with a blue car and a red car."}


def test_lint():
    assert captions.lint("a white car nearest the kerb") == []
    assert captions.lint("it hits the red car") == ["hit"]
    assert set(captions.lint("Crash, then the car comes to rest with damage")) == {"crash", "rest", "damage"}
    assert captions.lint("they collide and spin") == ["collid", "spin"]


def test_captions_valid_and_shared_parts_identical():
    caps = {arm: captions.caption_for(arm, SCENE, 6, STORY) for arm in ("A", "neutral", "wishful")}
    for arm, cap in caps.items():
        assert captions.validate(cap, 6) == [], arm
        assert list(cap) == captions.KEYS
        ev = cap["events"]
        assert ev[0]["time_range_sec"].startswith("0 to") and ev[-1]["time_range_sec"].endswith("to 6")
    for k in captions.KEYS:
        if k != "events":
            assert json.dumps(caps["A"][k]) == json.dumps(caps["neutral"][k]) == json.dumps(caps["wishful"][k])


def test_validate_rejects_bad():
    cap = captions.caption_for("A", SCENE, 6, STORY)
    cap["events"][0]["contained_actions"][0]["action"] = "<|Subject1|> hits the red car."
    assert any("banned" in e for e in captions.validate(cap, 6))
    cap = captions.caption_for("A", SCENE, 6, STORY)
    assert any("events end" in e for e in captions.validate(cap, 8))
    reordered = {k: cap[k] for k in reversed(captions.KEYS)}
    assert captions.validate(reordered, 6)


# ---------- stories ----------

def test_prefilter():
    ok = stories.normalise({"cars": {"A": {"speed_mph": 20, "actions": [{"t0": 0, "t1": 3, "action": "stop"}]},
                                     "B": {"speed_mph": 10, "actions": []}}}, "A", 6)
    assert stories.prefilter(ok)["ok"]
    bad = stories.normalise({"cars": {"A": {"speed_mph": 60, "actions": [{"t0": 0, "t1": 1, "action": "stop"}]},
                                      "B": {}}}, "A", 6)
    assert not stories.prefilter(bad)["ok"]
    weird = stories.normalise({"cars": {"A": {"actions": [{"t0": 0, "t1": 9, "action": "teleport"}]}}}, "A", 6)
    assert weird["cars"]["A"]["actions"] == [{"t0": 0.0, "t1": 6.0, "action": "hold", "value": None}]


# ---------- judge ----------

def test_playbook_table():
    for K, a, b, exp in [(4, 1, 0, .84), (4, 2, 0, .95), (4, 3, 1, .93), (6, 3, 0, .98), (6, 4.5, 1.5, .96), (8, 2, 0, .94)]:
        got = judge.compare(a, K, b, K)["P_A_gt_B"]
        assert abs(got - exp) <= 0.02, (K, a, b, got)


def test_distance_axial_heading():
    r = _end(0, 0, 10, 5, 5, 90)
    assert judge.distance(_end(0, 0, 190, 5, 5, 270), r) < 1e-9  # 180 deg flip = same axis
    assert abs(judge.distance(_end(3.5, 0, 10, 5, 5, 90), r) - 1.0) < 1e-9
    assert judge.distance({"A": None, "B": r["B"]}, r) is None


def test_verdict_clear_case():
    ref = _end(0, 0, 0, 10, 0, 90)
    A = [_end(0.5 * i, 0, 5, 10, 0.5, 90) for i in range(4)]          # all near the aftermath
    B = [_end(15 + i, 8, 60, -5, 9, 0) for i in range(4)]              # all far
    v = judge.verdict({"A": A, "B": B}, ref)
    assert v["arms"]["A"]["a"] == 4 and v["arms"]["B"]["a"] == 0
    assert v["P_A_gt_B"] > 0.95 and v["divergence_p"] <= 0.05
    assert not v["cant_tell"] and v["pick"] == "A", v["reasons"]
    for k in ("P_A", "interval", "cant_tell", "reasons", "arms", "divergence_p", "physics_judge", "blind_judges"):
        assert k in v


def test_verdict_cant_tell_cases():
    ref = _end(0, 0, 0, 10, 0, 90)
    same = [_end(0.3 * i, 0, 0, 10, 0, 90) for i in range(4)]
    v = judge.verdict({"A": same, "B": list(same)}, ref)
    assert v["cant_tell"] and any("grey zone" in r for r in v["reasons"])
    far = [_end(30, 30, 0, 40, 40, 0) for _ in range(4)]
    v = judge.verdict({"A": far, "B": [_end(-30, -30, 0, -40, -40, 0) for _ in range(4)]}, ref)
    assert v["cant_tell"] and any("neither" in r for r in v["reasons"])
    inval = [{"A": None, "B": None, "valid": False, "bucket": "invalid"}] * 3 + [same[0]]
    v = judge.verdict({"A": inval, "B": same}, ref)
    assert any("can't render" in r for r in v["reasons"])
    A = [_end(0.5 * i, 0, 5, 10, 0.5, 90) for i in range(4)]
    wish = [_end(0, 0, 0, 10, 0, 90, contact=True)]
    v = judge.verdict({"A": A, "B": [_end(15, 8, 60, -5, 9, 0)] * 4, "wishful": wish}, ref)
    assert any("no-collision control" in r for r in v["reasons"])


def test_permutation_min_p():
    ref = _end(0, 0, 0, 10, 0, 90)
    A = [_end(0.1 * i, 0, 0, 10, 0, 90) for i in range(3)]
    B = [_end(20 + 0.1 * i, 20, 0, 30, 20, 90) for i in range(3)]
    d = judge.divergence_test(A, B)
    # equal group sizes: the label-swapped split has the same statistic, so the floor is 2/20 = 0.1
    assert d["splits"] == 20 and abs(d["p"] - 2 / 20) < 1e-9
    assert judge.verdict({"A": A, "B": B}, ref)["divergence_p"] <= 0.1


# ---------- reactor cache ----------

def test_reactor_cache_hit_needs_no_network():
    tmp = Path(tempfile.mkdtemp())
    old = env.CACHE
    try:
        env.CACHE = tmp / "cache"
        frame = tmp / "f.png"
        shutil.copy(TBONE4 / "pre_crash.png", frame)
        spec = reactor.make_spec('{"x":1}', 7, 6, frame)
        h = reactor.spec_hash(spec)
        (env.CACHE / h).mkdir(parents=True)
        (env.CACHE / h / "output.mp4").write_bytes(b"fake")
        (env.CACHE / h / "result.json").write_text(json.dumps(
            {"messages": [{"type": "clip_generated", "data": {"clip": {"rewrite_status": "raw"}}}]}))
        res = reactor.generate(spec, tmp / "out")
        assert res["status"] == "cached" and res["rewrite_status"] == "raw"
        assert (tmp / "out" / "output.mp4").exists() and (tmp / "out" / "spec.json").exists()
        assert reactor.spec_hash({**spec, "frame_path": "/elsewhere.png"}) == h  # path is not part of the hash
        assert reactor.spec_hash({**spec, "seed": 8}) != h
    finally:
        env.CACHE = old
        shutil.rmtree(tmp)


# ---------- corroboration ----------

def test_corroboration_rule():
    from seer import corroborate as C
    assert C.decide("A", "A", "A") == "A" and C.decide("B", "B", "B") == "B"
    assert C.decide("A", "B", "A") == C.REFER and C.decide("A", "A", "B") == C.REFER
    assert C.decide(None, "A", "A") == C.REFER and C.decide("A", None, "A") == C.REFER
    assert C.decide("A", "A", None) == C.REFER
    ref = _end(0, 0, 0, 10, 0, 90)
    ends = {"A": [_end(5, 0, 0, 10, 0, 90, D=4.0), _end(6, 0, 0, 10, 0, 90, D=5.0)],
            "B": [_end(0, 1, 0, 10, 0, 90, D=1.0), {"A": None, "B": None, "valid": False, "bucket": "invalid", "D": None}]}
    wit = C.witness({"P_A": 0.3, "cant_tell": True, "reasons": ["x"], "pick": None}, ends, ref)
    assert (wit["votes_A"], wit["votes_B"], wit["pick_or_none"]) == (0, 1, "B")
    assert wit["median_end_error_m"]["B"] == 0.5
    phys = {"P_A": 0.02, "log10_LR": -1.6, "pick": "B", "eps_m": 3.0}
    vlm = {"pick": "B", "verdict": "B", "confidence": 0.9, "reasoning": "r", "model": "m"}
    v = C.apply({"P_A": 0.3, "cant_tell": True, "reasons": ["x"], "pick": None}, phys, vlm, wit)
    assert v["pick"] == "B" and v["final"] == "B" and not v["cant_tell"] and v["P_A"] == 0.02
    assert v["corroboration"]["witness"]["agrees_with_final"] is True
    assert v["corroboration"]["witness"]["pan_only"]["P_A"] == 0.3
    v = C.apply({"P_A": 0.3}, phys, {**vlm, "pick": None, "verdict": "cant_tell"}, wit)
    assert v["final"] == C.REFER and v["pick"] is None and v["cant_tell"]
    assert v["corroboration"]["witness"]["agrees_with_final"] is False
    v = C.apply({"P_A": 0.3}, phys, vlm, {**wit, "pick_or_none": None})
    assert v["final"] == C.REFER and v["corroboration"]["witness"]["agrees_with_final"] is None


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("ok  ", name)
            except Exception as e:  # noqa: BLE001
                fails += 1
                print("FAIL", name, repr(e))
    sys.exit(1 if fails else 0)
