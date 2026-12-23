import copy
import math
import unittest

from eval.replication import fit_fixed, assess
from eval.study import train, score
from eval.calibrate import fit


MODES = ("probability", "behavior", "combined")
WEIGHTS = {"probability": 1, "behavior": 0, "combined": 0.5}


def training_rows():
    return [
        {"p": [0.125, 0.875], "b": [0.375, 0.625],
         "truth": 0, "split": "train"},
        {"p": [0.75, 0.25], "b": [0.875, 0.125],
         "truth": 1, "split": "train"},
        {"p": [0.625, 0.75], "b": [0.875, 0.625],
         "truth": None, "split": "train"},
    ]


def make_models(threshold=1, scale=4):
    return {
        mode: {"w": weight, "s": scale, "threshold": threshold}
        for mode, weight in WEIGHTS.items()
    }


def feature(p=(0.125, 0.875), b=(0.25, 0.75), used=32):
    return {"p": list(p), "b": list(b), "used": used}


def block(full, p=None, used=8):
    return feature(full["p"] if p is None else p, full["b"], used)


def repeated_blocks(full, count=4, used=8):
    return [block(full, used=used) for _ in range(count)]


class FitFixedTests(unittest.TestCase):
    def test_preserves_single_channel_fits_and_calibrates_average(self):
        rows = training_rows()
        original = copy.deepcopy(rows)
        baseline = train(copy.deepcopy(rows))
        averaged = copy.deepcopy(rows)
        averaged[0]["p"] = [0.25, 0.75]
        averaged[1]["p"] = [0.8125, 0.1875]
        averaged[2]["p"] = [0.75, 0.6875]
        expected = dict(fit(averaged, "probability"))
        expected["w"] = 0.5

        result = fit_fixed(rows)

        self.assertEqual(rows, original)
        self.assertEqual(set(result), set(MODES))
        self.assertEqual(result["probability"], baseline["probability"])
        self.assertEqual(result["behavior"], baseline["behavior"])
        self.assertEqual(result["combined"], expected)
        for mode in MODES:
            self.assertEqual(set(result[mode]), {"w", "s", "threshold"})
            self.assertNotIsInstance(result[mode]["w"], bool)
            self.assertEqual(result[mode]["w"], WEIGHTS[mode])
            self.assertIn(result[mode]["s"], (1, 4, 16, 64, 256, 1024))
            threshold = result[mode]["threshold"]
            self.assertTrue(threshold == -1 or 0 <= threshold <= 1)

    def test_unknown_class_is_included_in_calibration(self):
        for unknown_p, unknown_b in (
            ([0, 1], [0, 1]),
            ([1, 0], [1, 0]),
            ([1, 1], [1, 1]),
            ([0, 0], [1, 1]),
        ):
            with self.subTest(p=unknown_p, b=unknown_b):
                rows = training_rows()
                rows[2]["p"] = unknown_p
                rows[2]["b"] = unknown_b
                rows = [rows[2], rows[0], rows[1]]
                original = copy.deepcopy(rows)
                averaged = copy.deepcopy(rows)
                for row in averaged:
                    row["p"] = [
                        (p + b) / 2 for p, b in zip(row["p"], row["b"])
                    ]
                expected = dict(fit(averaged, "probability"))
                expected["w"] = 0.5
                self.assertEqual(fit_fixed(rows)["combined"], expected)
                self.assertEqual(rows, original)

    def test_endpoint_distances_and_opposing_channels(self):
        rows = training_rows()
        rows[0].update(p=[0, 1], b=[1, 0])
        rows[1].update(p=[1, 0], b=[0, 1])
        rows[2].update(p=[1, 1], b=[1, 1])
        original = copy.deepcopy(rows)
        averaged = copy.deepcopy(rows)
        averaged[0]["p"] = [0.5, 0.5]
        averaged[1]["p"] = [0.5, 0.5]
        expected = dict(fit(averaged, "probability"))
        expected["w"] = 0.5
        self.assertEqual(fit_fixed(rows)["combined"], expected)
        self.assertEqual(rows, original)

    def test_invalid_training_collections(self):
        rows = training_rows()
        for invalid in (
            None,
            [],
            rows[:2],
            rows + [copy.deepcopy(rows[0])],
            [rows[0], rows[1], None],
            [rows[0], rows[1], []],
            [rows[0], rows[0], rows[2]],
            [rows[0], rows[1], rows[1]],
        ):
            with self.subTest(rows=invalid):
                before = copy.deepcopy(invalid)
                with self.assertRaises(ValueError):
                    fit_fixed(invalid)
                self.assertEqual(invalid, before)

    def test_invalid_training_fields(self):
        for key, values in (
            ("truth", (True, False, -1, 2, "0", 0.5)),
            ("split", ("blind", "test", "", None)),
            ("p", (None, [], [0], [0, 0, 0], [-0.01, 1],
                   [0, 1.01], [True, 0], ["0", 1], [math.nan, 0],
                   [0, math.inf], [0, -math.inf])),
            ("b", (None, [], [1], [0, 1, 0], [-0.01, 1],
                   [0, 1.01], [0, False], [None, 1], [0, math.nan],
                   [math.inf, 0], [-math.inf, 0])),
        ):
            for value in values:
                with self.subTest(key=key, value=value):
                    rows = training_rows()
                    rows[0][key] = value
                    before = copy.deepcopy(rows)
                    with self.assertRaises(ValueError):
                        fit_fixed(rows)
                    self.assertEqual(rows, before)

    def test_missing_training_fields(self):
        for key in ("p", "b", "truth", "split"):
            with self.subTest(key=key):
                rows = training_rows()
                del rows[2][key]
                with self.assertRaises(ValueError):
                    fit_fixed(rows)


class AssessTests(unittest.TestCase):
    def assert_result(self, result, expected_predictions, expected_votes):
        self.assertIsInstance(result, dict)
        self.assertEqual(set(result), {"predictions", "votes"})
        self.assertEqual(result["predictions"], expected_predictions)
        self.assertEqual(result["votes"], expected_votes)
        self.assertEqual(set(result["predictions"]), {"tokenizer", *MODES})
        self.assertEqual(set(result["votes"]), set(MODES))
        for mode in MODES:
            self.assertIs(type(result["votes"][mode]), int)
        for prediction in result["predictions"].values():
            if prediction is not None:
                self.assertEqual(
                    set(prediction), {"top", "confidence", "accepted"}
                )
                self.assertIs(type(prediction["accepted"]), bool)

    def assert_scored(self, models, full, blocks, votes):
        expected = copy.deepcopy(score(copy.deepcopy(models), copy.deepcopy(full)))
        for mode in MODES:
            expected[mode]["accepted"] = (
                expected[mode]["accepted"]
                and 4 * votes[mode] >= 3 * len(blocks)
            )
        result = assess(models, full, blocks)
        self.assert_result(result, expected, votes)
        return result

    def test_nonmutation_and_repeatability(self):
        models = fit_fixed(training_rows())
        full = feature()
        blocks = [
            block(full),
            block(full, [0.875, 0.125]),
            None,
            block(full, [0.5, 0.5]),
        ]
        before = copy.deepcopy((models, full, blocks))
        first = assess(models, full, blocks)
        self.assertEqual((models, full, blocks), before)
        second = assess(models, full, blocks)
        self.assertEqual(first, second)
        self.assertEqual((models, full, blocks), before)

    def test_missing_full_feature(self):
        for count in (4, 8):
            with self.subTest(count=count):
                predictions = {
                    "tokenizer": {"top": 0, "accepted": True, "confidence": 0.5},
                    "probability": None,
                    "behavior": None,
                    "combined": None,
                }
                self.assert_result(
                    assess(make_models(), None, [None] * count),
                    predictions,
                    dict.fromkeys(MODES, 0),
                )

    def test_missing_blocks_use_full_denominator(self):
        for count in (4, 8):
            full = feature(used=count * 8)
            for present in range(count + 1):
                with self.subTest(count=count, present=present):
                    blocks = repeated_blocks(full, present)
                    blocks += [None] * (count - present)
                    result = self.assert_scored(
                        make_models(), full, blocks, dict.fromkeys(MODES, present)
                    )
                    for mode in MODES:
                        self.assertIs(
                            result["predictions"][mode]["accepted"],
                            present >= 3 * count // 4,
                        )
                    self.assertTrue(
                        result["predictions"]["tokenizer"]["accepted"]
                    )

    def test_disagreement_at_and_below_stability_boundary(self):
        for count in (4, 8):
            full = feature(p=(0, 1), b=(0.375, 0.625), used=count * 8)
            for matching in (3 * count // 4 - 1, 3 * count // 4):
                with self.subTest(count=count, matching=matching):
                    blocks = repeated_blocks(full, matching)
                    blocks.extend(
                        block(full, [1, 0]) for _ in range(count - matching)
                    )
                    votes = {
                        "probability": matching,
                        "behavior": count,
                        "combined": matching,
                    }
                    result = self.assert_scored(make_models(), full, blocks, votes)
                    self.assertTrue(result["predictions"]["behavior"]["accepted"])
                    for mode in ("probability", "combined"):
                        self.assertIs(
                            result["predictions"][mode]["accepted"],
                            matching == 3 * count // 4,
                        )

    def test_channel_specific_votes_and_strict_block_ties(self):
        full = feature(p=(0, 1), b=(0.75, 0.25))
        blocks = [
            block(full, [0, 1]),
            block(full, [0.25, 0.75]),
            block(full, [0.5, 0.5]),
            block(full, [1, 0]),
        ]
        result = self.assert_scored(
            make_models(), full, blocks,
            {"probability": 2, "behavior": 4, "combined": 1},
        )
        self.assertEqual(result["predictions"]["probability"]["top"], 0)
        self.assertEqual(result["predictions"]["behavior"]["top"], 1)
        self.assertEqual(result["predictions"]["combined"]["top"], 0)

    def test_ties_do_not_vote_for_zero(self):
        full = feature(p=(0, 1), b=(0.5, 0.5))
        blocks = [block(full, [0.5, 0.5]) for _ in range(4)]
        result = self.assert_scored(
            make_models(), full, blocks, dict.fromkeys(MODES, 0)
        )
        for mode in MODES:
            self.assertFalse(result["predictions"][mode]["accepted"])

    def test_full_tie_has_no_strict_winner(self):
        full = feature(p=(0, 1), b=(1, 0))
        blocks = repeated_blocks(full)
        result = self.assert_scored(
            make_models(), full, blocks,
            {"probability": 4, "behavior": 4, "combined": 0},
        )
        self.assertFalse(result["predictions"]["combined"]["accepted"])
        self.assertEqual(result["predictions"]["combined"]["confidence"], 0.5)

    def test_full_tie_cannot_collect_strict_block_votes(self):
        full = feature(p=(0.5, 0.5), b=(0.5, 0.5))
        blocks = [block(full, [0, 1]) for _ in range(4)]
        result = self.assert_scored(
            make_models(), full, blocks, dict.fromkeys(MODES, 0)
        )
        for mode in MODES:
            self.assertFalse(result["predictions"][mode]["accepted"])

    def test_near_tie_is_a_strict_winner(self):
        larger = math.nextafter(0.5, 1.0)
        full = feature(p=(larger, 0.5), b=(larger, 0.5))
        result = self.assert_scored(
            make_models(), full, repeated_blocks(full), dict.fromkeys(MODES, 4)
        )
        for mode in MODES:
            self.assertEqual(result["predictions"][mode]["top"], 1)
            self.assertTrue(result["predictions"][mode]["accepted"])

    def test_threshold_is_inclusive_and_stability_cannot_restore_rejection(self):
        full = feature(p=(0.75, 0.25), b=(0.75, 0.25))
        for threshold, accepted in (
            (-1, False),
            (0, False),
            (math.nextafter(0.25, 0), False),
            (0.25, True),
            (math.nextafter(0.25, 1), True),
            (1, True),
        ):
            with self.subTest(threshold=threshold):
                result = self.assert_scored(
                    make_models(threshold), full, repeated_blocks(full),
                    dict.fromkeys(MODES, 4),
                )
                for mode in MODES:
                    prediction = result["predictions"][mode]
                    self.assertEqual(prediction["top"], 1)
                    self.assertIs(prediction["accepted"], accepted)

    def test_zero_threshold_accepts_zero_distance(self):
        full = feature(p=(0, 1), b=(0, 1))
        result = self.assert_scored(
            make_models(0), full, repeated_blocks(full), dict.fromkeys(MODES, 4)
        )
        for mode in MODES:
            self.assertTrue(result["predictions"][mode]["accepted"])

    def test_block_votes_ignore_acceptance_thresholds(self):
        full = feature(p=(0, 1), b=(0, 1))
        blocks = [block(full, [0.75, 1]) for _ in range(4)]
        result = self.assert_scored(
            make_models(0), full, blocks, dict.fromkeys(MODES, 4)
        )
        for mode in MODES:
            self.assertTrue(result["predictions"][mode]["accepted"])

    def test_independent_model_thresholds(self):
        models = make_models()
        models["probability"]["threshold"] = -1
        models["behavior"]["threshold"] = 0.25
        models["combined"]["threshold"] = 0.125
        full = feature()
        result = self.assert_scored(
            models, full, repeated_blocks(full), dict.fromkeys(MODES, 4)
        )
        self.assertFalse(result["predictions"]["probability"]["accepted"])
        self.assertTrue(result["predictions"]["behavior"]["accepted"])
        self.assertFalse(result["predictions"]["combined"]["accepted"])

    def test_all_valid_scales(self):
        full = feature(p=(0.5, 0.625), b=(0.5, 0.625))
        for scale in (1, 4, 16, 64, 256, 1024):
            with self.subTest(scale=scale):
                self.assert_scored(
                    make_models(scale=scale), full, repeated_blocks(full),
                    dict.fromkeys(MODES, 4),
                )

    def test_used_boundaries_and_partial_coverage(self):
        for count in (4, 8):
            for full_used, block_used in (
                (4 * count, 4),
                (8 * count, 8),
                (8 * count, 4),
                (4 * count + 1, 4),
            ):
                with self.subTest(
                    count=count, full_used=full_used, block_used=block_used
                ):
                    full = feature(used=full_used)
                    self.assert_scored(
                        make_models(), full,
                        repeated_blocks(full, count, block_used),
                        dict.fromkeys(MODES, count),
                    )

    def test_mixed_block_sizes_are_counted_equally(self):
        full = feature(used=20)
        blocks = [
            block(full, used=4),
            block(full, used=4),
            block(full, used=4),
            block(full, [1, 0], used=8),
        ]
        result = self.assert_scored(
            make_models(), full, blocks,
            {"probability": 3, "behavior": 4, "combined": 3},
        )
        for mode in MODES:
            self.assertTrue(result["predictions"][mode]["accepted"])


class AssessValidationTests(unittest.TestCase):
    def assert_invalid(self, models, full, blocks):
        before = copy.deepcopy((models, full, blocks))
        with self.assertRaises(ValueError):
            assess(models, full, blocks)
        self.assertEqual((models, full, blocks), before)

    def test_invalid_model_collections(self):
        full = feature()
        blocks = repeated_blocks(full)
        for invalid in (None, [], {}, "models"):
            with self.subTest(models=invalid):
                self.assert_invalid(invalid, full, blocks)
        for mode in MODES:
            with self.subTest(missing=mode):
                models = make_models()
                del models[mode]
                self.assert_invalid(models, full, blocks)
        models = make_models()
        models["tokenizer"] = {"w": 0, "s": 1, "threshold": 1}
        self.assert_invalid(models, full, blocks)

    def test_invalid_model_shape(self):
        full = feature()
        blocks = repeated_blocks(full)
        for mode in MODES:
            for invalid in (None, [], {}, 1):
                with self.subTest(mode=mode, invalid=invalid):
                    models = make_models()
                    models[mode] = invalid
                    self.assert_invalid(models, full, blocks)
            for key in ("w", "s", "threshold"):
                with self.subTest(mode=mode, missing=key):
                    models = make_models()
                    del models[mode][key]
                    self.assert_invalid(models, full, blocks)
            with self.subTest(mode=mode, extra=True):
                models = make_models()
                models[mode]["extra"] = 0
                self.assert_invalid(models, full, blocks)

    def test_invalid_model_values(self):
        full = feature()
        blocks = repeated_blocks(full)
        for mode in MODES:
            wrong_weights = [
                w for w in (0, 0.5, 1) if w != WEIGHTS[mode]
            ]
            wrong_weights.extend([
                True, False, None, "0.5", -1, 0.25, 1.01,
                math.nan, math.inf, -math.inf,
                math.nextafter(float(WEIGHTS[mode]), 2),
            ])
            for key, values in (
                ("w", wrong_weights),
                ("s", (True, False, None, "4", 0, -1, 2, 8, 1025,
                       4.5, math.nan, math.inf)),
                ("threshold", (True, False, None, "1", -2, -0.5,
                               math.nextafter(0, -1),
                               math.nextafter(1, 2), math.nan,
                               math.inf, -math.inf)),
            ):
                for value in values:
                    with self.subTest(mode=mode, key=key, value=value):
                        models = make_models()
                        models[mode][key] = value
                        self.assert_invalid(models, full, blocks)

    def test_missing_full_does_not_bypass_model_validation(self):
        models = make_models()
        models["combined"]["w"] = 1
        self.assert_invalid(models, None, [None] * 4)

    def test_invalid_block_collections(self):
        for invalid in (
            None, (), (None,) * 4, (None,) * 8, {}, "abcd",
            [], [None], [None] * 3, [None] * 5, [None] * 7, [None] * 9,
        ):
            with self.subTest(blocks=invalid):
                self.assert_invalid(make_models(), feature(), invalid)
                self.assert_invalid(make_models(), None, invalid)

    def test_invalid_feature_and_block_shapes(self):
        for invalid in (False, 0, "", [], {}, [0, 1]):
            with self.subTest(invalid=invalid):
                self.assert_invalid(make_models(), invalid, [None] * 4)
                self.assert_invalid(
                    make_models(), feature(), [None, invalid, None, None]
                )
        for key in ("p", "b", "used", "extra"):
            for target in ("full", "block"):
                with self.subTest(key=key, target=target):
                    full = feature()
                    blocks = repeated_blocks(full)
                    item = full if target == "full" else blocks[2]
                    if key == "extra":
                        item[key] = 1
                    else:
                        del item[key]
                    self.assert_invalid(make_models(), full, blocks)

    def test_invalid_distance_channels(self):
        invalid_channels = (
            None, True, 0, "01", {}, [], [0], [0, 1, 0],
            [True, 0], [0, False], ["0", 1], [0, None],
            [math.nextafter(0, -1), 1], [0, math.nextafter(1, 2)],
            [math.nan, 0], [0, math.nan], [math.inf, 0], [0, -math.inf],
        )
        for target in ("full", "block"):
            for channel in ("p", "b"):
                for invalid in invalid_channels:
                    with self.subTest(
                        target=target, channel=channel, invalid=invalid
                    ):
                        full = feature()
                        blocks = repeated_blocks(full)
                        item = full if target == "full" else blocks[1]
                        item[channel] = invalid
                        self.assert_invalid(make_models(), full, blocks)

    def test_invalid_full_used(self):
        for count in (4, 8):
            for used in (
                None, True, False, "32", 32.0, 4 * count - 1,
                8 * count + 1, math.nan, math.inf,
            ):
                with self.subTest(count=count, used=used):
                    self.assert_invalid(
                        make_models(), feature(used=used), [None] * count
                    )

    def test_invalid_block_used(self):
        for used in (None, True, False, "4", 4.0, 0, 3, 9, math.nan, math.inf):
            with self.subTest(used=used):
                full = feature()
                blocks = [None, None, block(full, used=used), None]
                self.assert_invalid(make_models(), full, blocks)

    def test_sum_of_block_used_cannot_exceed_full_used(self):
        for count in (4, 8):
            with self.subTest(count=count):
                full = feature(used=4 * count)
                blocks = repeated_blocks(full, count, used=4)
                blocks[-1]["used"] = 5
                self.assert_invalid(make_models(), full, blocks)

    def test_behavior_must_match_full_feature_exactly(self):
        for b in (
            [0.75, 0.25],
            [math.nextafter(0.25, 1), 0.75],
            [0.25, math.nextafter(0.75, 0)],
        ):
            with self.subTest(b=b):
                full = feature()
                blocks = repeated_blocks(full)
                blocks[-1]["b"] = b
                self.assert_invalid(make_models(), full, blocks)


if __name__ == "__main__":
    unittest.main()
