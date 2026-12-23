import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import run


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.plan = self.root / "plan.json"
        self.reference = self.root / "reference.json"
        self.manifest = self.root / "manifest.json"
        self.predictions = self.root / "predictions.jsonl"
        self.output = self.root / "reports"
        self.indices = list(range(12))
        self.ref = {
            "groups": [
                {"name": "Zulu", "values": [1] * 12},
                {"name": "Alpha", "values": [3] * 12},
                {"name": "Beta", "values": [5] * 12},
            ],
            "probes": [f"p{i}" for i in self.indices],
            "prefix": "begin",
            "suffix": "end",
            "sets": {"standard": self.indices.copy()},
        }
        self.cases = [
            self.case("t1", "c1", "tune", "Alpha"),
            self.case("t2", "c2", "tune", None),
            self.case("b1", "c3", "blind", "Zulu"),
            self.case("b2", "c4", "blind", None),
        ]
        self.rows = [
            {
                "alias": "b1",
                "counts": [20] + [21] * 12,
                "requests": 13,
                "signals": {"aux": ["Zulu", "Alpha"]},
                "confidence": {"tokenizer": 0.9, "aux": 1, "combined": 0.8},
            },
            {
                "alias": "b2",
                "counts": [20] + [29] * 12,
                "requests": 15,
                "signals": {"aux": []},
                "confidence": {"tokenizer": 0.7, "aux": 0.5, "combined": 0.6},
            },
        ]
        self.write_json(self.plan, self.cases)
        self.write_json(self.reference, self.ref)
        self.pin = run.freeze(self.plan, self.reference, self.manifest)

    def case(self, alias, checkpoint, split, truth):
        return {
            "alias": alias,
            "checkpoint": checkpoint,
            "split": split,
            "truth": truth,
            "set": self.indices.copy(),
            "model_id": "m1",
            "system": "s1",
            "quantization": "q1",
            "template": "f1",
            "repeat": 1,
            "sampling": {"temperature": 0},
        }

    @staticmethod
    def write_json(path, value):
        path.write_text(json.dumps(value), encoding="utf-8")

    def replay(self, rows=None, pin=None, split="blind"):
        if rows is None:
            rows = self.rows
        self.predictions.write_text(
            "".join(json.dumps(row) + "\n" for row in rows),
            encoding="utf-8",
        )
        return run.replay(
            self.manifest,
            self.pin if pin is None else pin,
            self.reference,
            split,
            self.predictions,
            self.output,
        )

    def assert_replay_rejected(self, rows=None, **kwargs):
        with self.assertRaises(ValueError):
            self.replay(rows, **kwargs)
        self.assertFalse(list(self.output.glob("*.json")))
        self.assertFalse(list(self.output.glob("*.md")))

    def assert_freeze_rejected(self, cases, ref=None):
        self.write_json(self.plan, cases)
        self.write_json(self.reference, self.ref if ref is None else ref)
        target = self.root / "rejected.json"
        with self.assertRaises(ValueError):
            run.freeze(self.plan, self.reference, target)
        self.assertFalse(target.exists())

    def test_freeze_and_replay_integrity_and_reports(self):
        self.assertEqual(self.pin, hashlib.sha256(self.manifest.read_bytes()).hexdigest())
        frozen = json.loads(self.manifest.read_bytes())
        self.assertEqual(frozen["cases"], self.cases)
        self.assertEqual(
            frozen["reference_sha256"],
            hashlib.sha256(self.reference.read_bytes()).hexdigest(),
        )
        result = self.replay(list(reversed(self.rows)))
        self.assertEqual(result["manifest_sha256"], self.pin)
        self.assertEqual(
            result["replay_sha256"],
            hashlib.sha256(self.predictions.read_bytes()).hexdigest(),
        )
        self.assertEqual(result["split"], "blind")
        self.assertEqual(result["requests_used"], 28)
        self.assertEqual(
            result["tokenizer_levels"], {"strong": 1, "likely": 0, "unknown": 1}
        )
        self.assertEqual(set(result["signals"]), {"aux", "tokenizer", "combined"})
        for name, ece in (("aux", 0.25), ("tokenizer", 0.2), ("combined", 0.3)):
            scores = result["signals"][name]
            self.assertEqual(scores["cases"], 2)
            self.assertEqual(scores["calibrated_cases"], 2)
            self.assertEqual(scores["top1"], 1)
            self.assertEqual(scores["top3"], 1)
            self.assertEqual(scores["unknown_correctness"], 1)
            self.assertEqual(scores["abstention"], 0.5)
            self.assertAlmostEqual(scores["ece"], ece)
        reports = list(self.output.glob("*.json"))
        self.assertEqual(len(reports), 1)
        self.assertEqual(json.loads(reports[0].read_bytes()), result)
        markdown = reports[0].with_suffix(".md").read_text(encoding="utf-8")
        self.assertIn("Requests used: 28", markdown)
        self.assertIn("Unknown correctness", markdown)
        self.assertIn("0.2000", markdown)

    def test_frozen_manifest_cannot_be_overwritten(self):
        original = self.manifest.read_bytes()
        self.cases[0]["repeat"] = 2
        self.write_json(self.plan, self.cases)
        with self.assertRaises(FileExistsError):
            run.freeze(self.plan, self.reference, self.manifest)
        self.assertEqual(self.manifest.read_bytes(), original)

    def test_manifest_tampering_rejected(self):
        frozen = json.loads(self.manifest.read_bytes())
        frozen["cases"][2]["truth"] = "Alpha"
        self.write_json(self.manifest, frozen)
        self.assert_replay_rejected()

    def test_wrong_pin_rejected(self):
        wrong = ("0" if self.pin[0] != "0" else "1") + self.pin[1:]
        self.assert_replay_rejected(pin=wrong)

    def test_reference_raw_byte_tampering_rejected(self):
        self.reference.write_bytes(self.reference.read_bytes() + b"\n")
        self.assert_replay_rejected()

    def test_checkpoint_leakage_across_variants_rejected(self):
        cases = copy.deepcopy(self.cases)
        cases[2]["checkpoint"] = cases[0]["checkpoint"]
        cases[2]["template"] = "f2"
        cases[2]["model_id"] = "m2"
        self.assert_freeze_rejected(cases)

    def test_same_split_checkpoint_variants_allowed(self):
        cases = copy.deepcopy(self.cases)
        variant = copy.deepcopy(cases[2])
        variant.update(alias="b3", template="f2", repeat=2)
        cases.append(variant)
        run.validate(cases, self.ref)

    def test_each_split_requires_known_and_unknown(self):
        for split in ("tune", "blind"):
            for truth in (None, "Zulu"):
                with self.subTest(split=split, truth=truth):
                    cases = copy.deepcopy(self.cases)
                    for case in cases:
                        if case["split"] == split:
                            case["truth"] = truth
                    self.assert_freeze_rejected(cases)

    def test_duplicate_alias_across_splits_rejected(self):
        cases = copy.deepcopy(self.cases)
        cases[2]["alias"] = cases[0]["alias"]
        self.assert_freeze_rejected(cases)

    def test_missing_experimental_controls_rejected(self):
        for field in ("model_id", "system", "quantization", "template", "repeat", "sampling"):
            with self.subTest(field=field):
                cases = copy.deepcopy(self.cases)
                del cases[2][field]
                self.assert_freeze_rejected(cases)

    def test_invalid_probe_sets_rejected_even_when_listed(self):
        for indices in (
            list(range(11)),
            list(range(12)) + [0],
            [0] * 12,
            [-1] + list(range(1, 12)),
            list(range(11)) + [12],
            [False] + list(range(1, 12)),
        ):
            with self.subTest(indices=indices):
                ref = copy.deepcopy(self.ref)
                ref["sets"]["invalid"] = indices
                cases = copy.deepcopy(self.cases)
                cases[2]["set"] = indices
                self.assert_freeze_rejected(cases, ref)

    def test_unlisted_probe_permutation_rejected(self):
        cases = copy.deepcopy(self.cases)
        cases[2]["set"].reverse()
        self.assert_freeze_rejected(cases)

    def test_missing_and_duplicate_prediction_rows_rejected(self):
        for rows in (
            [],
            self.rows[:1],
            self.rows[1:],
            [self.rows[0], self.rows[0]],
            self.rows + [self.rows[1]],
        ):
            with self.subTest(aliases=[row["alias"] for row in rows]):
                self.assert_replay_rejected(rows)

    def test_foreign_split_and_unknown_aliases_rejected(self):
        for alias in ("t1", "t2", "absent"):
            with self.subTest(alias=alias):
                rows = copy.deepcopy(self.rows)
                rows[0]["alias"] = alias
                self.assert_replay_rejected(rows)
        self.assert_replay_rejected(split="other")

    def test_reserved_signal_names_rejected(self):
        for name in ("tokenizer", "combined"):
            with self.subTest(name=name):
                rows = copy.deepcopy(self.rows)
                for row in rows:
                    row["signals"][name] = []
                self.assert_replay_rejected(rows)

    def test_invalid_signal_names_rejected(self):
        for name in ("", " ", "a b", "a|b", "a\nb", "a/b", "<tag>"):
            with self.subTest(name=name):
                rows = copy.deepcopy(self.rows)
                for row in rows:
                    row["signals"][name] = []
                with self.assertRaises(ValueError):
                    self.replay(rows)

    def test_signal_names_cannot_collide_in_report(self):
        rows = copy.deepcopy(self.rows)
        for row in rows:
            row["signals"].update({"a_b": [], "a|b": ["Alpha"]})
        self.assert_replay_rejected(rows)

    def test_unknown_confidence_signal_rejected(self):
        rows = copy.deepcopy(self.rows)
        rows[0]["confidence"]["unregistered"] = 0.9
        self.assert_replay_rejected(rows)

    def test_inconsistent_signal_coverage_rejected(self):
        rows = copy.deepcopy(self.rows)
        rows[1]["signals"] = {}
        self.assert_replay_rejected(rows)

    def test_invalid_rankings_rejected(self):
        for ranking in (["Zulu", "Zulu"], ["absent"], "Zulu", None, [1]):
            with self.subTest(ranking=ranking):
                rows = copy.deepcopy(self.rows)
                rows[0]["signals"]["aux"] = ranking
                self.assert_replay_rejected(rows)

    def test_invalid_counts_rejected(self):
        invalid = [
            [],
            [1] * 12,
            [1] * 14,
            [-1] + [1] * 12,
            [1] * 12 + [-1],
            [True] + [1] * 12,
            [1] * 12 + [False],
            [1] * 12 + [1.0],
            [1] * 12 + ["1"],
            [1] * 12 + [None],
        ]
        for counts in invalid:
            with self.subTest(counts=counts):
                rows = copy.deepcopy(self.rows)
                rows[0]["counts"] = counts
                self.assert_replay_rejected(rows)

    def test_invalid_request_totals_rejected(self):
        for requests in (-1, 0, 12, 13.0, True, "13", None):
            with self.subTest(requests=requests):
                rows = copy.deepcopy(self.rows)
                rows[0]["requests"] = requests
                self.assert_replay_rejected(rows)

    def test_tokenizer_tie_preserves_reference_group_order(self):
        groups = [
            {"name": "Zulu", "values": [1] * 12},
            {"name": "Alpha", "values": [1] * 12},
            {"name": "Beta", "values": [2] * 12},
        ]
        for ordered in (groups, [groups[1], groups[0], groups[2]]):
            with self.subTest(first=ordered[0]["name"]):
                ranking, level = run.tokenizer([0] + [1] * 12, self.indices, ordered)
                self.assertEqual(level, "likely")
                self.assertEqual(ranking, [group["name"] for group in ordered])

    def test_fusion_tie_preserves_reference_group_order(self):
        rows = copy.deepcopy(self.rows)
        rows[0]["counts"] = [0] * 13
        rows[0]["signals"] = {"first": ["Alpha"], "second": ["Zulu"]}
        rows[1]["signals"] = {"first": [], "second": []}
        for row in rows:
            row.pop("confidence")
        result = self.replay(rows)
        self.assertEqual(result["signals"]["tokenizer"]["abstention"], 1)
        self.assertEqual(result["signals"]["combined"]["top1"], 1)
        self.assertEqual(result["signals"]["combined"]["unknown_correctness"], 1)

    def test_reciprocal_rank_fusion_and_abstention(self):
        rows = copy.deepcopy(self.rows)
        rows[0]["counts"] = [0] * 13
        rows[0]["signals"] = {
            "one": ["Alpha", "Zulu"],
            "two": ["Beta", "Zulu"],
            "three": ["Zulu"],
            "silent": [],
        }
        rows[1]["signals"] = {name: [] for name in rows[0]["signals"]}
        for row in rows:
            row.pop("confidence")
        result = self.replay(rows)
        combined = result["signals"]["combined"]
        self.assertEqual(combined["top1"], 1)
        self.assertEqual(combined["abstention"], 0.5)
        self.assertEqual(combined["unknown_correctness"], 1)
        self.assertIsNone(combined["ece"])

    def test_tokenizer_threshold_boundaries(self):
        for exact, runner_up, expected in (
            (8, 0, "unknown"),
            (9, 0, "likely"),
            (10, 0, "likely"),
            (11, 8, "strong"),
            (11, 9, "likely"),
            (12, 9, "strong"),
            (12, 10, "likely"),
        ):
            with self.subTest(exact=exact, runner_up=runner_up):
                groups = [
                    {"name": "Zulu", "values": [0] * exact + [1] * (12 - exact)},
                    {"name": "Alpha", "values": [0] * runner_up + [2] * (12 - runner_up)},
                ]
                ranking, level = run.tokenizer([0] * 13, self.indices, groups)
                self.assertEqual(level, expected)
                self.assertEqual(ranking, [] if expected == "unknown" else ["Zulu", "Alpha"])

    def test_tokenizer_uses_baseline_and_probe_order(self):
        groups = [
            {"name": "Zulu", "values": list(range(-6, 6))},
            {"name": "Alpha", "values": list(reversed(range(-6, 6)))},
        ]
        indices = list(reversed(self.indices))
        counts = [6] + list(reversed(range(12)))
        ranking, level = run.tokenizer(counts, indices, groups)
        self.assertEqual(ranking, ["Zulu", "Alpha"])
        self.assertEqual(level, "strong")


class MetricsTests(unittest.TestCase):
    def test_unknown_correctness_and_known_abstentions(self):
        rows = [
            (None, [], None),
            (None, ["Alpha"], None),
            (None, ["Zulu"], None),
            ("Zulu", [], None),
            ("Zulu", ["Alpha", "Zulu"], None),
            ("Alpha", ["Alpha"], None),
            ("Beta", ["Alpha", "Zulu", "Delta", "Beta"], None),
        ]
        scores = run.metrics(rows)
        self.assertEqual(scores["cases"], 7)
        self.assertAlmostEqual(scores["top1"], 2 / 7)
        self.assertAlmostEqual(scores["top3"], 3 / 7)
        self.assertAlmostEqual(scores["abstention"], 2 / 7)
        self.assertAlmostEqual(scores["unknown_correctness"], 1 / 3)
        self.assertEqual(scores["calibrated_cases"], 0)
        self.assertIsNone(scores["ece"])

    def test_ece_weighted_by_calibrated_cases_within_bins(self):
        rows = [
            ("Zulu", ["Zulu"], 0.81),
            ("Zulu", ["Alpha"], 0.89),
            (None, [], 0.25),
            (None, ["Alpha"], 0.0),
            ("Alpha", ["Alpha"], 1.0),
            ("Zulu", [], None),
        ]
        scores = run.metrics(rows)
        self.assertEqual(scores["calibrated_cases"], 5)
        self.assertAlmostEqual(scores["ece"], (2 * abs(0.5 - 0.85) + 0.75) / 5)
        self.assertAlmostEqual(scores["unknown_correctness"], 0.5)

    def test_ece_bin_edges_and_maximum_confidence(self):
        rows = [
            (None, [], 0.099),
            (None, ["Alpha"], 0.1),
            ("Zulu", ["Zulu"], 0.9),
            ("Zulu", ["Alpha"], 1.0),
        ]
        scores = run.metrics(rows)
        self.assertAlmostEqual(scores["ece"], (0.901 + 0.1 + 0.9) / 4)
        self.assertEqual(scores["calibrated_cases"], 4)

    def test_ece_perfect_calibration_with_mixed_outcomes(self):
        rows = [
            (None, [], 0.5),
            (None, ["Alpha"], 0.5),
            ("Zulu", ["Zulu"], 1),
            ("Zulu", [], 0),
        ]
        self.assertEqual(run.metrics(rows)["ece"], 0)

    def test_invalid_confidence_rejected(self):
        for value in (-0.01, 1.01, True, False, "0.5", float("nan"), float("inf")):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    run.metrics([(None, [], value), ("Zulu", ["Zulu"], None)])


if __name__ == "__main__":
    unittest.main()
