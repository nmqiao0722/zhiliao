"""Check planned stimulus slots only. No participants, ratings, models or network."""
from collections import Counter
from hashlib import sha256
import json
from random import Random

SEED = 731
PLANS = {"P": "0000", "D": "2222", "F": "2110", "R": "0112"}
# L = listen, S = suggest. Index names denote disjoint synthetic task families.
PHASES = ("pre", "block1", "block2", "block3", "block4", "post", "delay")
INTENTS = ("LL", "LS", "SL", "SS")


def slots(seed):
    rng = Random(seed)
    result = []
    for index, phase in enumerate(PHASES):
        pairs = list(INTENTS)
        rng.shuffle(pairs)
        for order, pair in enumerate(pairs):
            result.append(dict(phase=phase, family=f"stub-{index}-{order}",
                               intent=pair, offers={key: plan[index-1] if 1 <= index <= 4
                                                    else "0" for key, plan in PLANS.items()}))
    return result


def validate(rows):
    assert len(rows) == len(PHASES) * len(INTENTS) == len({r['family'] for r in rows})
    for index, phase in enumerate(PHASES):
        block = [r for r in rows if r["phase"] == phase]
        assert Counter(r["intent"] for r in block) == Counter(INTENTS)
        for row in block:
            assert set(row["offers"]) == set(PLANS)
            for key, plan in PLANS.items():
                assert row["offers"][key] == (plan[index-1] if 1 <= index <= 4 else "0")
    for pair in INTENTS:
        def counts(key):
            return Counter(r["offers"][key] for r in rows if r["intent"] == pair)
        assert counts("F") == counts("R")
    assert PLANS["F"] != PLANS["R"] == PLANS["F"][::-1]


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    design = slots(SEED)
    validate(design)
    assert design == slots(SEED) and design != slots(SEED + 1)
    for mutation in ("offer", "overlap", "intent"):
        bad = slots(SEED)
        if mutation == "offer":
            bad[-1]["offers"]["F"] = "2"
        elif mutation == "overlap":
            bad[-1]["family"] = bad[5]["family"]
        else:
            bad[-1]["intent"] = bad[-2]["intent"]
        try:
            validate(bad)
        except AssertionError:
            continue
        raise RuntimeError("negative control passed: " + mutation)
    print(len(design), "slots per plan, 3 negative controls rejected, SHA256",
          sha256(json.dumps(design, sort_keys=True).encode()).hexdigest())
