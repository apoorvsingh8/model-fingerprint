import copy
import itertools
import json
import math
import unittest

from eval.calibrate import fit, predict


WEIGHTS = {
    "probability": (1,),
    "behavior": (0,),
    "combined": (0, 0.25, 0.5, 0.75, 1),
}
SCALES = (1, 4, 16, 64, 256, 1024)


def row(p, b, truth):
    return {"p": list(p), "b": list(b), "truth": truth, "split": "train"}


def training_rows():
    return [
        row([0.05, 0.85], [0.35, 0.65], 0),
        row([0.85, 0.15], [0.65, 0.25], 1),
        row([0.15, 0.55], [0.75, 0.05], 1),
        row([0.65, 0.25], [0.05, 0.85], 0),
        row([0.35, 0.45], [0.25, 0.55], 1),
        row([0.75, 0.65], [0.85, 0.55], 0),
        row([0.25, 0.25], [0.5, 0.5], 1),
        row([0.55, 0.95], [0.75, 0.85], None),
        row([0.95, 0.65], [0.85, 0.75], None),
        row([0.45, 0.45], [0.35, 0.35], None),
    ]


def distances(record, weight):
    return tuple(
        weight * p + (1 - weight) * b
        for p, b in zip(record["p"], record["b"])
    )


def exhaustive_fit(rows, mode):
    known = [record for record in rows if record["truth"] is not None]
    unknown = [record for record in rows if record["truth"] is None]
    candidates = []
    for weight, scale in itertools.product(WEIGHTS[mode], SCALES):
        errors = []
        for record in known:
            pair = distances(record, weight)
            top = min(range(2), key=pair.__getitem__)
            confidence = 1 / (1 + math.exp(-scale * (max(pair) - min(pair))))
            target = int(top == record["truth"])
            errors.append((confidence - target) ** 2)
        candidates.append((math.fsum(errors) / len(known), scale, weight))
    _, scale, weight = min(candidates)

    thresholds = {-1}
    thresholds.update(min(distances(record, weight)) for record in rows)
    scores = []
    for threshold in sorted(thresholds):
        correct = 0
        abstained = 0
        for record in rows:
            pair = distances(record, weight)
            accepted = pair[0] != pair[1] and min(pair) <= threshold
            if record["truth"] is None:
                abstained += int(not accepted)
            elif accepted:
                correct += int(pair[record["truth"]] < pair[1 - record["truth"]])
        score = (correct * len(unknown) + abstained * len(known))
        scores.append((-score, threshold))
    _, threshold = min(scores)
    return {"w": weight, "s": scale, "threshold": threshold}


class CalibrationTests(unittest.TestCase):
    def assert_prediction(self, result, top, confidence, accepted):
        self.assertIs(type(result), dict)
        self.assertEqual(set(result), {"top", "confidence", "accepted"})
        self.assertIs(type(result["top"]), int)
        self.assertIs(type(result["confidence"]), float)
        self.assertIs(type(result["accepted"]), bool)
        self.assertEqual(result["top"], top)
        self.assertAlmostEqual(result["confidence"], confidence, places=14)
        self.assertIs(result["accepted"], accepted)

    def assert_model(self, model, expected):
        self.assertIs(type(model), dict)
        self.assertEqual(set(model), {"w", "s", "threshold"})
        for key in model:
            self.assertIn(type(model[key]), (int, float))
            self.assertTrue(math.isfinite(model[key]))
        self.assertEqual(model, expected)
        self.assertEqual(json.loads(json.dumps(model, allow_nan=False)), model)

    def test_exhaustive_grid(self):
        datasets = [training_rows()]
        for offset in range(5):
            records = []
            for index in range(24):
                values = [
                    ((index * factor + offset * shift + shift) % 17) / 16
                    for factor, shift in ((3, 1), (7, 2), (11, 3), (13, 5))
                ]
                truth = (0, 1, None, 1, 0, 0)[(index + offset) % 6]
                records.append(row(values[:2], values[2:], truth))
            datasets.append(records)

        for index, records in enumerate(datasets):
            for mode in WEIGHTS:
                with self.subTest(dataset=index, mode=mode):
                    expected = exhaustive_fit(records, mode)
                    model = fit(copy.deepcopy(records), mode)
                    self.assert_model(model, expected)
                    self.assert_model(fit(list(reversed(records)), mode), expected)

    def test_combined_interior_weight(self):
        records = [
            row([0, 1], [0.75, 0.25], 0),
            row([0.75, 0.25], [0, 1], 0),
            row([1, 0], [0.25, 0.75], 1),
            row([0.25, 0.75], [1, 0], 1),
            row([0.875, 1], [0.875, 1], None),
        ]
        expected = {"w": 0.5, "s": 256, "threshold": 0.375}
        self.assert_model(fit(records, "combined"), expected)

    def test_scale_breaks_tie_before_weight(self):
        records = [
            row([0, 0.5], [0, 0.125], truth)
            for truth in [0] * 5 + [1] * 3
        ]
        records.append(row([0.75, 1], [0.75, 1], None))
        self.assert_model(
            fit(records, "combined"),
            {"w": 1, "s": 1, "threshold": 0},
        )

    def test_equal_losses_prefer_smallest_scale_then_weight(self):
        records = [
            row([0, 0], [1, 1], 0),
            row([1, 1], [0, 0], 1),
            row([0.25, 0.25], [0.75, 0.75], None),
        ]
        for mode, weights in WEIGHTS.items():
            with self.subTest(mode=mode):
                self.assert_model(
                    fit(records, mode),
                    {"w": min(weights), "s": 1, "threshold": -1},
                )

    def test_identical_channels_prefer_smallest_weight(self):
        records = [
            row([0, 1], [0, 1], 0),
            row([1, 0], [1, 0], 1),
            row([0.5, 1], [0.5, 1], None),
        ]
        self.assert_model(
            fit(records, "combined"),
            {"w": 0, "s": 64, "threshold": 0},
        )

    def test_unknown_rows_do_not_affect_brier_selection(self):
        known = [
            row([0, 0.5], [0, 0.125], truth)
            for truth in [0] * 5 + [1] * 3
        ]
        for unknown in (
            row([0, 1], [0.5, 0.5], None),
            row([0.5, 0.5], [1, 0], None),
            row([0.25, 0.75], [0.75, 0.25], None),
        ):
            with self.subTest(unknown=unknown):
                records = known + [copy.deepcopy(unknown) for _ in range(50)]
                model = fit(records, "combined")
                self.assertEqual((model["w"], model["s"]), (1, 1))
                self.assert_model(model, exhaustive_fit(records, "combined"))

    def test_threshold_tie_prefers_sentinel(self):
        records = [
            row([0, 1], [0, 1], 0),
            row([1, 0], [1, 0], 1),
            row([0, 1], [0, 1], None),
        ]
        model = fit(records, "probability")
        self.assertEqual(model["threshold"], -1)
        self.assert_prediction(predict(model, [0, 1], [0, 1]), 0, 1.0, False)

    def test_threshold_tie_prefers_smallest_observed_distance(self):
        records = [
            row([0.125, 1], [0.125, 1], 0),
            row([1, 0.125], [1, 0.125], 1),
            row([0.25, 0.75], [0.25, 0.75], 1),
            row([0.5, 0.5], [0.5, 0.5], None),
            row([0.875, 1], [0.875, 1], None),
        ]
        for mode in WEIGHTS:
            with self.subTest(mode=mode):
                model = fit(records, mode)
                self.assertEqual(model["threshold"], 0.125)
                self.assert_model(model, exhaustive_fit(records, mode))

    def test_balanced_score_uses_all_known_and_all_unknown(self):
        records = [
            row([0, 1], [0, 1], 0),
            row([1, 0.5], [1, 0.5], 1),
            row([0.25, 1], [0.25, 1], None),
        ]
        records.extend(row([0.75, 1], [0.75, 1], None) for _ in range(8))
        model = fit(records, "behavior")
        self.assertEqual(model["threshold"], 0.5)
        self.assert_model(model, exhaustive_fit(records, "behavior"))

    def test_tied_known_rows_remain_in_score_denominator(self):
        records = [
            row([0, 1], [0, 1], 0),
            row([1, 0.5], [1, 0.5], 1),
            row([0.25, 1], [0.25, 1], None),
            row([0.75, 1], [0.75, 1], None),
            row([0.875, 1], [0.875, 1], None),
        ]
        records.extend(row([0, 0], [0, 0], 0) for _ in range(4))
        self.assertEqual(fit(records, "combined")["threshold"], 0)

    def test_predict_numeric_and_channel_selection(self):
        p = [0.125, 0.875]
        b = [0.625, 0.375]
        for weight, top, gap, minimum in (
            (0, 1, 0.25, 0.375),
            (0.25, 0, 0, 0.5),
            (0.5, 0, 0.25, 0.375),
            (0.75, 0, 0.5, 0.25),
            (1, 0, 0.75, 0.125),
        ):
            for scale in SCALES:
                with self.subTest(weight=weight, scale=scale):
                    model = {"w": weight, "s": scale, "threshold": minimum}
                    confidence = 1 / (1 + math.exp(-scale * gap))
                    self.assert_prediction(
                        predict(model, p, b), top, confidence, gap != 0
                    )

    def test_predict_rejection_preserves_top_and_confidence(self):
        model = {"w": 0.5, "s": 4, "threshold": 0.25}
        confidence = 1 / (1 + math.exp(-1))
        self.assert_prediction(
            predict(model, [0.75, 0.5], [0.75, 0.5]), 1, confidence, False
        )
        model["threshold"] = 0.5
        self.assert_prediction(
            predict(model, [0.75, 0.5], [0.75, 0.5]), 1, confidence, True
        )
        model["threshold"] = math.nextafter(0.5, 0)
        self.assert_prediction(
            predict(model, [0.75, 0.5], [0.75, 0.5]), 1, confidence, False
        )

    def test_exact_ties_and_near_ties(self):
        model = {"w": 1, "s": 1024, "threshold": 1}
        for value in (0, 0.5, 1):
            with self.subTest(value=value):
                self.assert_prediction(
                    predict(model, [value, value], [1, 0]), 0, 0.5, False
                )
        higher = math.nextafter(0.5, 1)
        confidence = 1 / (1 + math.exp(-1024 * (higher - 0.5)))
        self.assert_prediction(
            predict(model, [higher, 0.5], [0, 1]), 1, confidence, True
        )
        self.assert_prediction(
            predict(model, [0.5, higher], [1, 0]), 0, confidence, True
        )

    def test_json_model_boundaries(self):
        for weight, scale, threshold in itertools.product(
            WEIGHTS["combined"], SCALES, (-1, 0, 1)
        ):
            with self.subTest(weight=weight, scale=scale, threshold=threshold):
                model = json.loads(json.dumps({
                    "w": weight, "s": scale, "threshold": threshold
                }))
                self.assert_prediction(
                    predict(model, [1, 0], [1, 0]),
                    1,
                    1 / (1 + math.exp(-scale)),
                    threshold >= 0,
                )

    def test_invalid_rows_container(self):
        records = training_rows()
        for invalid in (None, True, False, 0, "", {}, (), tuple(records), [], iter(records)):
            with self.subTest(invalid=repr(invalid)):
                with self.assertRaises(ValueError):
                    fit(invalid, "combined")

    def test_invalid_row_shape(self):
        class DictSubclass(dict):
            pass

        valid = training_rows()[0]
        invalid_rows = [
            None, True, 1, "row", [], tuple(valid.items()),
            DictSubclass(valid), dict(valid, extra=0),
        ]
        for key in valid:
            invalid_rows.append({k: v for k, v in valid.items() if k != key})
        for invalid in invalid_rows:
            with self.subTest(invalid=repr(invalid)):
                with self.assertRaises(ValueError):
                    fit(training_rows() + [invalid], "combined")

    def test_invalid_truth(self):
        class IntSubclass(int):
            pass

        for truth in (True, False, 0.0, 1.0, -1, 2, "0", "1", [], {}, IntSubclass(1)):
            with self.subTest(truth=repr(truth)):
                with self.assertRaises(ValueError):
                    fit(training_rows() + [row([0, 1], [1, 0], truth)], "combined")

    def test_missing_training_classes(self):
        for present in ((0,), (1,), (None,), (0, 1), (0, None), (1, None)):
            records = [row([0, 1], [1, 0], truth) for truth in present]
            for mode in WEIGHTS:
                with self.subTest(present=present, mode=mode):
                    with self.assertRaises(ValueError):
                        fit(records, mode)

    def test_rejects_nontraining_split_even_with_complete_training_rows(self):
        for split in ("test", "validation", "held-out", "Train", "train ", "", None, True, 0, []):
            for truth in (0, 1, None):
                with self.subTest(split=repr(split), truth=truth):
                    invalid = row([0, 1], [1, 0], truth)
                    invalid["split"] = split
                    with self.assertRaises(ValueError):
                        fit(training_rows() + [invalid], "combined")

    def test_invalid_modes(self):
        for mode in (None, True, False, 0, 1, "", "Probability", "combined ", "both", [], {}):
            with self.subTest(mode=repr(mode)):
                with self.assertRaises(ValueError):
                    fit(training_rows(), mode)

    def test_invalid_distances_in_fit_and_predict(self):
        invalid_pairs = [
            None, True, False, 0, 1.0, "01", {}, {0: 0, 1: 1},
            (0, 1), [], [0], [0, 0.5, 1], [[0], [1]],
        ]
        for value in (
            True, False, None, "0", "1", [], {}, 1j,
            -1, 2, math.nextafter(0, -1), math.nextafter(1, 2),
            math.nan, math.inf, -math.inf,
        ):
            invalid_pairs.extend(([value, 0], [1, value]))

        for field, mode, weight in (("p", "behavior", 0), ("b", "probability", 1)):
            for invalid in invalid_pairs:
                with self.subTest(field=field, invalid=repr(invalid)):
                    record = row([0, 1], [1, 0], None)
                    record[field] = invalid
                    with self.assertRaises(ValueError):
                        fit(training_rows() + [record], mode)
                    model = {"w": weight, "s": 4, "threshold": 1}
                    with self.assertRaises(ValueError):
                        predict(model, record["p"], record["b"])

    def test_invalid_model_shape(self):
        valid = {"w": 0.5, "s": 16, "threshold": 0.625}
        invalid_models = [
            None, True, False, 0, "", json.dumps(valid), [], tuple(valid.items()),
            {}, dict(valid, extra=1),
        ]
        for key in valid:
            invalid_models.append({k: v for k, v in valid.items() if k != key})
        for model in invalid_models:
            with self.subTest(model=repr(model)):
                with self.assertRaises(ValueError):
                    predict(model, [0, 1], [1, 0])

    def test_invalid_model_values(self):
        common = [
            None, True, False, "0", "1", [], {}, math.nan, math.inf, -math.inf
        ]
        invalid = {
            "w": [
                -1, 2, 0.1, 0.3, math.nextafter(0, 1),
                math.nextafter(0.25, 0), math.nextafter(0.5, 1),
                math.nextafter(1, 2),
            ],
            "s": [
                -1, 0, 2, 3, 8, 32, 128, 512, 1025,
                math.nextafter(1, 2), math.nextafter(64, 0),
            ],
            "threshold": [
                -2, -0.5, math.nextafter(-1, 0), math.nextafter(-1, -2),
                math.nextafter(0, -1), math.nextafter(1, 2), 2,
            ],
        }
        for field, values in invalid.items():
            for value in common + values:
                with self.subTest(field=field, value=repr(value)):
                    model = {"w": 0.5, "s": 16, "threshold": 0.625}
                    model[field] = value
                    with self.assertRaises(ValueError):
                        predict(model, [0, 1], [1, 0])


if __name__ == "__main__":
    unittest.main()
