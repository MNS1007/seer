"""Caption variants for the PAN-judge experiments. Story text only; the same template for both stories.

S1stop (E4): S1's physics wording, 10 s, plus a final event where both drivers brake to a stop and stay
stopped, so the clip ends on still cars instead of mid-slide. No outcome words in the story arms.
"""
from physics import strategies as S


def s1stop(case, letter, seconds=10):
    c, _ = S.s1(case, letter, seconds=8)
    keep = c["events"]
    A, B = S.SUBJ["A"], S.SUBJ["B"]
    keep.append(S.ev(3, 8, seconds, "Both drivers brake to a stop and both cars stay stopped; nothing else moves.",
                     [f"{A} brakes to a stop and stays stopped.", f"{B} brakes to a stop and stays stopped."]))
    return c, S.validate(c, seconds)


def rich(case, letter, seconds=8, variant="rich"):
    """Prompt lab's rich raw caption (pan_prompts/builder.py, ladder R3): layout in image terms, distances, models,
    masses, km/h, physics wording; story JSON and start-frame facts only (pan_prompts.cases)."""
    from pan_prompts import builder as PB
    from pan_prompts import cases as PCases
    c = PB.build_caption(PCases.story_from_case(case, letter, seconds), PCases.sfm_from_case(case), variant, seconds)
    return c, S.validate(c, seconds)


BUILDERS = {"S1stop": s1stop, "R3": rich}
