import copy
import json
import unittest
from unittest.mock import patch

from eval.reliability import summarize
from eval.study_report import evaluate


MODES = ("probability", "behavior", "combined", "tokenizer")
LEARNED = MODES[:3]
BASELINE = {"top": 0, "confidence": 0.5, "accepted": True}
REPORT_KEYS = {
    "predictions",
    "valid_n",
    "top1",
    "top3",
    "accuracy",
    "coverage",
    "unknown_rejected",
    "reliability5",
    "reliability10",
}


def feature(p, b, used=32):
    return {"p": list(p), "b": list(b), "used": used}


def study():
    return {
        "models": {
            "probability": {"w": 1, "s": 4, "threshold": 0.25},
            "behavior": {"w": 0, "s": 4, "threshold": 0.25},
            "combined": {"w": 1, "s": 4, "threshold": 0.25},
        },
        "targets": [
            {"truth": 1, "feature": feature([0.75, 0.25], [0.125, 0.5], 32)},
            {"truth": None, "feature": feature([0.5, 0.375], [0.5, 0.125], 64)},
            {"truth": 0, "feature": feature([0.375, 0.75], [0.25, 0.75], 48)},
        ],
    }


class StudyReportTests(unittest.TestCase):
    def assert_report(self, data, result, expected):
        self.assertIs(type(result), dict)
        self.assertEqual(set(result), set(MODES))
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        for mode in MODES:
            with self.subTest(mode=mode):
                report = result[mode]
                self.assertIs(type(report), dict)
                self.assertEqual(set(report), REPORT_KEYS)
                predictions = report["predictions"]
                self.assertIs(type(predictions), list)
                self.assertEqual(len(predictions), 3)
                rows = []
                for target, prediction, wanted in zip(
                    data["targets"], predictions, expected[mode], strict=True
                ):
                    if wanted is None:
                        self.assertIsNone(prediction)
                        continue
                    self.assertIs(type(prediction), dict)
                    self.assertEqual(set(prediction), set(BASELINE))
                    self.assertIs(type(prediction["top"]), int)
                    self.assertEqual(prediction["top"], wanted[0])
                    self.assertIs(prediction["accepted"], wanted[1])
                    self.assertIn(type(prediction["confidence"]), (int, float))
                    self.assertGreaterEqual(prediction["confidence"], 0.0)
                    self.assertLessEqual(prediction["confidence"], 1.0)
                    if mode == "tokenizer":
                        self.assertEqual(prediction, BASELINE)
                    rows.append({**prediction, "truth": target["truth"]})

                known = [row for row in rows if row["truth"] is not None]
                correct = [row for row in known if row["top"] == row["truth"]]
                self.assertIs(type(report["valid_n"]), int)
                self.assertEqual(report["valid_n"], len(rows))
                metrics = {
                    "top1": len(correct) / 2,
                    "top3": len(known) / 2,
                    "accuracy": sum(row["accepted"] for row in correct) / 2,
                    "coverage": sum(row["accepted"] for row in rows) / 3,
                }
                for key, value in metrics.items():
                    self.assertIn(type(report[key]), (int, float))
                    self.assertAlmostEqual(report[key], value)
                self.assertIs(
                    report["unknown_rejected"],
                    not any(row["truth"] is None and row["accepted"] for row in rows),
                )
                for bins in (5, 10):
                    reliability = report[f"reliability{bins}"]
                    if rows:
                        self.assertEqual(reliability, summarize(copy.deepcopy(rows), bins))
                        self.assertEqual(reliability["n"], len(rows))
                    else:
                        self.assertIsNone(reliability)

    def test_real_models_threshold_rejection_and_input_order(self):
        data = study()
        original = copy.deepcopy(data)
        result = evaluate(data)
        self.assertEqual(data, original)
        self.assertEqual(evaluate(data), result)
        self.assertEqual(data, original)
        p = [(1, True), (1, False), (0, False)]
        self.assert_report(
            data,
            result,
            {
                "probability": p,
                "behavior": [(0, True), (1, True), (0, True)],
                "combined": p,
                "tokenizer": [(0, True)] * 3,
            },
        )
        self.assertEqual(result["probability"]["top1"], 1.0)
        self.assertEqual(result["probability"]["accuracy"], 0.5)
        self.assertEqual(result["behavior"]["coverage"], 1.0)
        self.assertFalse(result["behavior"]["unknown_rejected"])
        self.assertTrue(result["probability"]["unknown_rejected"])

    def test_combined_uses_supplied_weight_and_preserves_rejected_confidence(self):
        data = study()
        data["models"]["combined"]["w"] = 0
        data["targets"][0]["feature"] = feature([0.5, 0.25], [0.375, 0.625])
        data["targets"][1]["feature"] = feature([0.625, 0.375], [0.25, 0.5])
        result = evaluate(data)
        self.assertEqual(result["combined"], result["behavior"])
        self.assertNotEqual(result["combined"], result["probability"])
        for mode in LEARNED:
            with self.subTest(mode=mode):
                first, second, _ = result[mode]["predictions"]
                self.assertIs(first["accepted"], mode == "probability")
                self.assertIs(second["accepted"], mode != "probability")
                self.assertGreater(first["confidence"], 0.5)
                self.assertAlmostEqual(first["confidence"], second["confidence"])

    def test_ties_are_valid_but_rejected_even_at_or_below_threshold(self):
        data = study()
        for target, distance in zip(data["targets"], (0.0, 0.25, 0.125), strict=True):
            target["feature"] = feature([distance] * 2, [distance] * 2)
        result = evaluate(data)
        for mode in LEARNED:
            with self.subTest(mode=mode):
                report = result[mode]
                self.assertEqual(report["valid_n"], 3)
                self.assertEqual(report["top3"], 1.0)
                self.assertEqual(report["accuracy"], 0.0)
                self.assertEqual(report["coverage"], 0.0)
                self.assertIs(report["unknown_rejected"], True)
                self.assertEqual(len(report["predictions"]), 3)
                for prediction in report["predictions"]:
                    self.assertIs(type(prediction["top"]), int)
                    self.assertIn(prediction["top"], (0, 1))
                    self.assertIs(prediction["accepted"], False)
                    self.assertAlmostEqual(prediction["confidence"], 0.5)
                for bins in (5, 10):
                    self.assertEqual(report[f"reliability{bins}"]["n"], 3)

    def test_missing_known_counts_as_incorrect_and_missing_unknown_as_rejected(self):
        data = study()
        data["targets"][0]["feature"] = None
        data["targets"][1]["feature"] = None
        result = evaluate(data)
        self.assert_report(
            data,
            result,
            {
                "probability": [None, None, (0, False)],
                "behavior": [None, None, (0, True)],
                "combined": [None, None, (0, False)],
                "tokenizer": [(0, True)] * 3,
            },
        )

    def test_only_unknown_has_features(self):
        data = study()
        data["targets"][0]["feature"] = None
        data["targets"][2]["feature"] = None
        self.assert_report(
            data,
            evaluate(data),
            {
                "probability": [None, (1, False), None],
                "behavior": [None, (1, True), None],
                "combined": [None, (1, False), None],
                "tokenizer": [(0, True)] * 3,
            },
        )

    def test_all_features_missing_keeps_baseline_and_null_reliability(self):
        data = study()
        for target in data["targets"]:
            target["feature"] = None
        self.assert_report(
            data,
            evaluate(data),
            {
                **{mode: [None] * 3 for mode in LEARNED},
                "tokenizer": [(0, True)] * 3,
            },
        )

    def test_relabeling_changes_metrics_without_changing_predictions(self):
        data = study()
        original = evaluate(data)
        for target, truth in zip(data["targets"], (None, 0, 1), strict=True):
            target["truth"] = truth
        relabeled = evaluate(data)
        for mode in MODES:
            with self.subTest(mode=mode):
                self.assertEqual(
                    original[mode]["predictions"], relabeled[mode]["predictions"]
                )
        self.assertEqual(relabeled["probability"]["top1"], 0.0)
        self.assertIs(relabeled["probability"]["unknown_rejected"], False)

    def test_inference_receives_only_models_and_available_features(self):
        import eval.study as study_module
        import eval.study_report as report_module

        data = study()
        data["targets"][1]["feature"] = None
        original = copy.deepcopy(data)
        real_score = study_module.score
        calls = []

        def record(models, feature):
            calls.append(copy.deepcopy((models, feature)))
            return real_score(models, feature)

        aliases = {
            name: record
            for name, value in vars(report_module).items()
            if value is real_score
        }
        with patch.object(study_module, "score", record), patch.dict(
            vars(report_module), aliases
        ):
            result = evaluate(data)
        self.assertEqual(data, original)
        self.assertEqual(
            calls,
            [
                (original["models"], target["feature"])
                for target in original["targets"]
                if target["feature"] is not None
            ],
        )
        for index in (0, 2):
            scores = real_score(original["models"], original["targets"][index]["feature"])
            for mode in MODES:
                self.assertEqual(result[mode]["predictions"][index], scores[mode])


class StudyReportValidationTests(unittest.TestCase):
    def assert_invalid_at(self, path, values):
        for value in values:
            with self.subTest(path=path, value=value):
                data = study()
                parent = data
                for key in path[:-1]:
                    parent = parent[key]
                parent[path[-1]] = value
                with self.assertRaises(ValueError):
                    evaluate(data)

    def test_invalid_root_and_container_types(self):
        for value in (None, False, 1, "study", [], tuple(study().items())):
            with self.subTest(root=value):
                with self.assertRaises(ValueError):
                    evaluate(value)
        self.assert_invalid_at(("models",), [None, [], True, "models"])
        self.assert_invalid_at(
            ("targets",), [None, {}, True, tuple(study()["targets"]), "targets"]
        )
        self.assert_invalid_at(("targets", 0), [None, [], 1, "target"])
        self.assert_invalid_at(("targets", 0, "feature"), [False, [], 0, "feature"])
        for mode in LEARNED:
            self.assert_invalid_at(("models", mode), [None, [], False, "model"])

    def test_missing_and_extra_fields_at_every_level(self):
        paths = [
            (),
            ("models",),
            *(("models", mode) for mode in LEARNED),
            *(("targets", index) for index in range(3)),
            *(("targets", index, "feature") for index in range(3)),
        ]
        for path in paths:
            data = study()
            node = data
            for key in path:
                node = node[key]
            for key in list(node):
                with self.subTest(path=path, missing=key):
                    value = node.pop(key)
                    try:
                        with self.assertRaises(ValueError):
                            evaluate(data)
                    finally:
                        node[key] = value
            with self.subTest(path=path, extra=True):
                node["metadata"] = "unexpected"
                with self.assertRaises(ValueError):
                    evaluate(data)

    def test_wrong_mode_name_even_with_correct_count(self):
        data = study()
        data["models"]["tokenizer"] = data["models"].pop("combined")
        with self.assertRaises(ValueError):
            evaluate(data)

    def test_target_count_and_truth_multiplicity(self):
        targets = study()["targets"]
        self.assert_invalid_at(
            ("targets",), [[], targets[:1], targets[:2], targets + [targets[0]]]
        )
        for labels in ((0, 0, None), (1, 1, None), (0, 1, 1), (None, None, 0)):
            with self.subTest(labels=labels):
                data = study()
                for target, truth in zip(data["targets"], labels, strict=True):
                    target["truth"] = truth
                with self.assertRaises(ValueError):
                    evaluate(data)

    def test_truth_rejects_bool_float_and_wrong_classes(self):
        self.assert_invalid_at(("targets", 0, "truth"), [True, 1.0, "1", 2, -1, [], {}])
        self.assert_invalid_at(("targets", 2, "truth"), [False, 0.0, "0"])
        self.assert_invalid_at(("targets", 1, "truth"), ["None", "unknown", -1, False])

    def test_used_requires_integer_in_inclusive_range(self):
        self.assert_invalid_at(
            ("targets", 1, "feature", "used"),
            [31, 65, -1, 0, 32.0, 64.0, "32", None, True, False],
        )
        for used in (32, 64):
            with self.subTest(used=used):
                data = study()
                for target in data["targets"]:
                    target["feature"]["used"] = used
                self.assertEqual(evaluate(data)["combined"]["valid_n"], 3)

    def test_distance_vectors_require_two_numeric_entries(self):
        for key in ("p", "b"):
            path = ("targets", 1, "feature", key)
            self.assert_invalid_at(
                path,
                [
                    None,
                    False,
                    0.25,
                    "01",
                    {},
                    (0.0, 0.25),
                    [],
                    [0.25],
                    [0.0, 0.25, 0.5],
                ],
            )
            for index in (0, 1):
                self.assert_invalid_at(
                    path + (index,), [True, False, None, "0.25", [], {}]
                )

    def test_model_parameters_require_numeric_values_even_without_features(self):
        for mode in LEARNED:
            for key in ("w", "s", "threshold"):
                for value in (True, False, None, "0.25", [], {}):
                    with self.subTest(mode=mode, key=key, value=value):
                        data = study()
                        for target in data["targets"]:
                            target["feature"] = None
                        data["models"][mode][key] = value
                        with self.assertRaises(ValueError):
                            evaluate(data)


if __name__ == "__main__":
    unittest.main()
