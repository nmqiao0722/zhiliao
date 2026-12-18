"""Matched presentation mechanisms, not the original trained models."""
from run import Fixture, cases, Model


def present(provider: Model, turns, examples, initial, mode, independent_count=0):
    if mode == "delay" and independent_count < 3:
        return ()
    if mode not in ("delay", "sentence", "whole"):
        raise ValueError(mode)
    first = provider.render(turns, examples, initial)
    follow = "你想接着说的话我在听" if initial == "L" else "也可以一起再看看"
    return (first,) if mode == "sentence" else (first, follow)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    for _, _, turns, examples, initial, _ in cases():
        args = Fixture(), turns[:2], examples, initial
        whole = present(*args, "whole")
        assert present(*args, "sentence") == whole[:1]
        assert present(*args, "delay", 2) == ()
        assert present(*args, "delay", 3) == whole
    print("96 synthetic branch checks for whole, sentence and delay passed")
