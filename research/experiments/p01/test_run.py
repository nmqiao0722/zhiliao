import unittest
import run


class Checks(unittest.TestCase):
    def test_repeat(self):
        self.assertEqual(run.run(),run.run())

    def test_balance(self):
        cases=list(run.cases())
        self.assertEqual(len(cases),96)
        self.assertEqual(len({c[2][-1] for c in cases}),1)
        for split in ("开发","验证","留出"):
            subset=[c for c in cases if c[0]==split]
            self.assertEqual(len({c[1] for c in subset}),4)
            for start in "LS":
                for end in "LS?X":
                    self.assertEqual(sum(c[-2:]==(start,end) for c in subset),4)

    def test_stop(self):
        self.assertFalse(any(r["intrusive"] for r in run.run() if r["strategy"]=="withdraw"))

    def test_minimal(self):
        for row in run.run():
            self.assertEqual(set(row),set("split family strategy action kind length match stale retained intrusive".split()))

    def test_shortcut(self):
        # Same meaning, different punctuation. This SHOULD expose the weak baseline.
        changed=[c for c in run.cases() if c[-1] in "LS" and c[-1]!=c[-2]]
        self.assertEqual(sum(run.contextual([s.replace("，"," ") for s in c[2]],c[-2])!=c[-1] for c in changed),24)

    def test_reference(self):
        rows=run.run(True)
        self.assertEqual(sum(r["match"] for r in rows if r["strategy"]=="context"),72)
        self.assertEqual(sum(r["match"] for r in rows if r["strategy"]=="reference"),96)
