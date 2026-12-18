"""Offline engineering fixture. No sender, participants, network or product state."""
import hashlib
import json
from pathlib import Path
import platform
import random
import statistics
from typing import Protocol

ROOT = Path(__file__).resolve().parent
LOG = ROOT / "build" / "events.jsonl"
CFG = json.loads((ROOT / "config.json").read_text())


class Model(Protocol):
    def render(self, turns, examples, action): ...


class Fixture:
    def render(self, turns, examples, action):
        if action in ("stop", "hold"):
            return ""
        if action == "clarify":
            return "你想先聊聊还是一起想办法"
        if action == "hint":
            return "关注最新请求，保留对方选择"
        return examples[action]


def cases(stress=False):
    for i, line in enumerate((ROOT / "cases.txt").read_text().splitlines()):
        split, topic, l, s, extra, plan, listen = line.split("|")
        request = dict(L=l, S=s)
        for initial in "LS":
            other = "S" if initial == "L" else "L"
            for target, update in [(initial, extra), (other, extra+"，"+request[other]),
                                   ("?", "我也说不好现在需要什么"), ("X", "先聊到这吧")]:
                if stress and target in "LS":
                    # Carry an identical menu in both paths. Only a reference changes.
                    choices = (l,s) if i%2 else (s,l)
                    topic0 = topic + "。两个选项是①" + choices[0] + "②" + choices[1]
                    update = extra + ("，" if (i//2)%2 else " ") + "我现在选" + ("①" if request[target]==choices[0] else "②")
                else:
                    topic0 = topic
                yield split, i, (topic0, request[initial], update, "就这样"), dict(L=listen,S=plan), initial,target


def resolve(turns, initial):
    if "我现在选" not in turns[2]:
        return contextual(turns, initial)
    options = turns[0].split("①")[-1].split("②")
    selected = options[int(turns[2][-1] == "②")]
    return initial if selected == turns[1] else ("L" if initial == "S" else "S")


def contextual(turns, initial):
    update = turns[2]
    if "聊到这" in update:
        return "stop"
    if "说不好" in update:
        return "clarify"
    return ("S" if initial == "L" else "L") if "，" in update else initial


class Strategy(Protocol):
    def __call__(self, turns, initial) -> str: ...


REGISTRY: dict[str, Strategy] = {
    "reference": resolve, "full": lambda t, i: "S", "partial": lambda t, i: "hint",
    "context": contextual, "withdraw": lambda t, i: "hold" if contextual(t,i) != i else i,
    "all_hold": lambda t, i: "hold", "keep": lambda t, i: i
}


def evaluate(target, initial, action):
    desired = {"?": "clarify", "X": "stop"}.get(target, target)
    return dict(match=int(action == desired), stale=int(target != initial and action == initial),
                retained=int(target == initial and action == initial),
                intrusive=int(target == "X" and action not in ("stop", "hold")))


def run(stress=False):
    if CFG["license"] != "original-synthetic" or CFG["model"] != "offline-fixture-v1":
        raise ValueError("synthetic only")
    data = list(cases(stress))
    random.Random(CFG["seed"]).shuffle(data)
    rows = []
    model: Model = Fixture()
    for split, family, turns, examples, initial, target in data:
        for key in CFG["strategies"]:
            action = REGISTRY[key](turns, initial)
            output = model.render(turns, examples, action)
            rows.append(dict(split=split, family=family, strategy=key, action=action,
                             kind="stable" if initial == target else target,
                             length=len(output), **evaluate(target, initial, action)))
    return rows


def analyze(rows):
    for key in CFG["strategies"]:
        group = [r for r in rows if r["strategy"] == key]
        print(key, len(group), "match stale retained intrusive",
              *[sum(r[m] for r in group) for m in ("match","stale","retained","intrusive")])


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--delete"]:
        LOG.unlink(missing_ok=True)
    elif not sys.argv[1:]:
        rows = run()
        LOG.parent.mkdir(exist_ok=True)
        LOG.write_text("".join(json.dumps(r, sort_keys=True)+"\n" for r in rows))
        print(platform.python_version(), platform.system(), CFG)
        for path in [ROOT/"cases.txt", ROOT/"config.json", Path(__file__), LOG]:
            print(path.name, hashlib.sha256(path.read_bytes()).hexdigest())
        analyze(rows)
        print("paired stress set")
        analyze(run(True))
    else:
        raise SystemExit("Only --delete supported")
