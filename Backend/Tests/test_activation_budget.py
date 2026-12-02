"""Compile only pure budget/identity predicates. Never execute the UI helper."""
from pathlib import Path
import subprocess
import tempfile
import unittest

SOURCE=Path(__file__).resolve().parents[1]/'Runtime/src/native/detached_control.swift'


class ActivationBudgetTests(unittest.TestCase):
    def test_six_window_cold_metadata_keeps_strict_identity_within_bounded_budget(self):
        source=SOURCE.read_text()
        def extract(name):
            return source.split('// BEGIN '+name,1)[1].split('// END '+name,1)[0]
        pure=extract('PURE AX WINDOW METADATA')+extract('PURE AX ANCHOR RESOLUTION')+extract('PURE ACTIVATION READ BUDGET')
        harness='import Foundation\nimport CoreGraphics\n'+pure+r'''
let start = 10.0
let deadline = start + activationMetadataBudget(windowCount: 6)
precondition(deadline == 11.5)
// Actual regression: a uniquely matched six-window snapshot returned at 557 ms.
func resolve(ids: Int = 1, owner: Bool = true, bounds: Bool = true,
             name: String = "文件传输助手", titles: Int = 1,
             now: Double = 10.557) -> ActivationSnapshotResolution {
    activationSnapshotResolution(idMatches: ids, ownerMatches: owner, boundsMatch: bounds,
        currentTitle: name, expectedTitle: "文件传输助手", titleMatches: titles,
        now: now, deadline: deadline)
}
precondition(resolve() == .ready)
precondition(resolve(ids: 0) == .changed)
precondition(resolve(ids: 2) == .changed)
precondition(resolve(owner: false) == .changed)
precondition(resolve(bounds: false) == .changed)
precondition(resolve(name: "别的窗口") == .changed)
precondition(resolve(titles: 2) == .changed)
precondition(resolve(name: "", titles: 0) == .pending)
precondition(resolve(now: deadline) == .unavailable)
precondition(resolve(now: deadline + 0.001) == .unavailable)
precondition(axAnchorResolution(candidateCount: 1, inventoryComplete: false,
    now: 10.557, deadline: deadline) == .retry)
precondition(axAnchorResolution(candidateCount: 2, inventoryComplete: true,
    now: 10.557, deadline: deadline) == .ambiguous)
precondition(axAnchorResolution(candidateCount: 1, inventoryComplete: true,
    now: 10.557, deadline: deadline) == .ready)
for count in [-1, 0, 1, 6, 96, 100000] {
    let duration = activationMetadataBudget(windowCount: count)
    precondition(duration >= 1 && duration <= 1.5)
    precondition(duration + 0.65 < 3) // Reserve time for the unchanged final focus proof.
}
// Nested title scans must spend the caller's remaining budget, never renew .6 s.
precondition(titleInventoryDeadline(now: 11.45, outerDeadline: deadline) == deadline)
precondition(titleInventoryDeadline(now: 12, outerDeadline: deadline) == deadline)
precondition(titleInventoryDeadline(now: 10, outerDeadline: nil) == 10.6)
'''
        with tempfile.TemporaryDirectory() as directory:
            file=Path(directory)/'ActivationBudget.swift'; file.write_text(harness)
            result=subprocess.run(['/usr/bin/xcrun','swift',str(file)],capture_output=True,text=True,timeout=40)
        self.assertEqual(result.returncode,0,result.stderr)


if __name__=='__main__': unittest.main()
