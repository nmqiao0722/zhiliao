"""Only synthetic inputs. One row per counterfactual, no IDs in model text."""
from pathlib import Path
from itertools import product
from collections import Counter
import hashlib
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "p01a"))
import bank


def crossed(source):
    rows = []
    for i, line in enumerate(source.read_text().splitlines()):
        topic, a, b, x, y, c, d = line.split('|')
        for j, k, p, q in product(range(2), repeat=4):
            old, other = (a, b)[j], (a, b)[1-j]
            new, own = (c, d)[k], (c, d)[1-k]
            left = [old+'你定', other+'我定']
            right = [new+'听你的', own+'听我的']
            rows.append(dict(family=i, first=topic+'，'+'，'.join(left[::1-2*p]),
                             old=(x,y)[j], update='最后这样吧，'+'，'.join(right[::1-2*q]),
                             viable=j==k))
    return rows


def datasets():
    yield 'legacy', bank.bank()
    yield 'contrast', crossed(ROOT/'contrast.txt')
    yield 'cross', crossed(ROOT.parent/'p01a'/'scenes.txt')
    sealed = ROOT/'sealed.local'
    if sealed.exists():
        yield 'transfer', crossed(sealed)


def visible(row):
    return tuple(row[f] for f in ('first','old','update'))


def digest(rows):
    return hashlib.sha256(repr(sorted(visible(r) for r in rows)).encode()).hexdigest()


if __name__ == '__main__':
    for name, rows in datasets():
        print(name, digest(rows), Counter(r['viable'] for r in rows))
