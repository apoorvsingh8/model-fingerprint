"""Run with python3 -m unittest discover -s eval. All fixtures are synthetic."""
import json
import tempfile
import unittest
from pathlib import Path

from run import freeze, replay, tokenizer, validate


class Fixture(unittest.TestCase):
    def setUp(self):
        self.idx = list(range(12))
        self.groups = [dict(name=n, values=[v]*12, models=[dict(repo=n, vocab=16)])
                       for n, v in [("a", 1), ("b", 2)]]
        self.ref = dict(prefix="<", suffix=">", sets=[self.idx], groups=self.groups,
                        probes=list("abcdefghijkl"))
        self.cases = [dict(alias=f"x{i}", checkpoint=f"c{i}", set=self.idx,
                           split="blind" if i >= 2 else "tune", truth=y,
                           model_id=f"m{i}", system="s0", quantization="q0",
                           template="t0", repeat=0, sampling={"temperature": 0})
                      for i, y in enumerate(["a", None, "a", None])]

    def test_leakage(self):
        self.cases[2]["checkpoint"] = self.cases[0]["checkpoint"]
        with self.assertRaisesRegex(ValueError, "leakage"):
            validate(self.cases, self.ref)

    def test_thresholds(self):
        for exact, expected in [(11, "strong"), (9, "likely"), (8, "unknown")]:
            counts = [10] + [11]*exact + [14]*(12-exact)
            self.assertEqual(tokenizer(counts, self.idx, self.groups)[1], expected)
        self.groups[1]["values"] = [1]*10 + [2]*2
        self.assertEqual(tokenizer([4]+[5]*12, self.idx, self.groups)[1], "likely")

    def test_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan, ref, manifest, log = [root/n for n in ("plan", "ref", "manifest", "log")]
            plan.write_text(json.dumps(self.cases))
            ref.write_text(json.dumps(self.ref))
            pin = freeze(plan, ref, manifest)
            rows = [dict(alias=alias, counts=[7]+[v]*12, requests=13,
                         confidence={"combined": 0.8})
                    for alias, v in [("x2", 8), ("x3", 12)]]
            log.write_text("\n".join(map(json.dumps, rows)))
            args = manifest, pin, ref, "blind", log, root
            result = replay(*args)
            self.assertEqual(result["requests_used"], 26)
            m = result["signals"]["combined"]
            self.assertEqual((m["top1"], m["top3"], m["unknown_correctness"]), (1, 1, 1))
            self.assertEqual(m["abstention"], 0.5)
            self.assertAlmostEqual(m["ece"], 0.2)
            self.assertEqual(len(list(root.glob("*.md"))), 1)
            manifest.write_bytes(manifest.read_bytes()+b" ")
            with self.assertRaisesRegex(ValueError, "checksum"):
                replay(*args)


if __name__ == "__main__":
    unittest.main()
