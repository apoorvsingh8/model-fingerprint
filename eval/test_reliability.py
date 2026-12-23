import copy
import math
import unittest

from eval.reliability import summarize


def row(truth=1, top=1, confidence=0.75, accepted=True):
    return {
        "truth": truth,
        "top": top,
        "confidence": confidence,
        "accepted": accepted,
    }


def bucket(n=0, confidence=None, accuracy=None):
    return {"n": n, "confidence": confidence, "accuracy": accuracy}


class IntSubclass(int):
    pass


class FloatSubclass(float):
    pass


class DictSubclass(dict):
    pass


class TestSummarize(unittest.TestCase):
    def assert_metric(self, actual, expected):
        if expected is None:
            self.assertIsNone(actual)
        else:
            self.assertIn(type(actual), (int, float))
            self.assertTrue(math.isfinite(actual))
            self.assertTrue(
                math.isclose(actual, expected, rel_tol=1e-14, abs_tol=1e-15),
                f"{actual!r} != {expected!r}",
            )

    def assert_report(self, actual, expected):
        self.assertIsInstance(actual, dict)
        self.assertEqual(set(actual), set(expected))
        for key in ("n", "known", "unknown"):
            self.assertIs(type(actual[key]), int)
            self.assertEqual(actual[key], expected[key])
        for key in (
            "accuracy",
            "coverage",
            "accepted_accuracy",
            "unknown_false_acceptance",
            "brier",
            "ece",
        ):
            with self.subTest(metric=key):
                self.assert_metric(actual[key], expected[key])
        self.assertIsInstance(actual["curve"], list)
        self.assertEqual(len(actual["curve"]), len(expected["curve"]))
        for index, (observed, wanted) in enumerate(
            zip(actual["curve"], expected["curve"])
        ):
            with self.subTest(bin=index):
                self.assertIsInstance(observed, dict)
                self.assertEqual(set(observed), {"n", "confidence", "accuracy"})
                self.assertIs(type(observed["n"]), int)
                self.assertEqual(observed["n"], wanted["n"])
                self.assert_metric(observed["confidence"], wanted["confidence"])
                self.assert_metric(observed["accuracy"], wanted["accuracy"])

    def test_mixed_default_bins(self):
        rows = [
            row(0, 0, 0, True),
            row(1, 0, 0.1, False),
            row(None, 1, 0.2, True),
            row(1, 1, 0.4, False),
            row(0, 1, 0.6, True),
            row(1, 1, 0.8, True),
            row(None, 0, 1, False),
        ]
        expected = {
            "n": 7,
            "known": 5,
            "unknown": 2,
            "accuracy": 2 / 5,
            "coverage": 4 / 7,
            "accepted_accuracy": 2 / 4,
            "unknown_false_acceptance": 1 / 2,
            "brier": (1 + 0.01 + 0.04 + 0.36 + 0.36 + 0.04 + 1) / 7,
            "ece": (0.9 + 0.2 + 0.6 + 0.6 + 0.8) / 7,
            "curve": [
                bucket(2, 0.05, 0.5),
                bucket(1, 0.2, 0),
                bucket(1, 0.4, 1),
                bucket(1, 0.6, 0),
                bucket(2, 0.9, 0.5),
            ],
        }
        self.assert_report(summarize(rows), expected)
        self.assert_report(summarize(list(reversed(rows)), bins=5), expected)

    def test_all_unknown(self):
        rows = [
            row(None, 0, 0, True),
            row(None, 1, 0.5, True),
            row(None, 0, 1, False),
        ]
        self.assert_report(
            summarize(rows, bins=2),
            {
                "n": 3,
                "known": 0,
                "unknown": 3,
                "accuracy": None,
                "coverage": 2 / 3,
                "accepted_accuracy": 0,
                "unknown_false_acceptance": 2 / 3,
                "brier": 1.25 / 3,
                "ece": 0.5,
                "curve": [bucket(1, 0, 0), bucket(2, 0.75, 0)],
            },
        )

    def test_all_rejected_known_predictions_still_contribute_to_calibration(self):
        rows = [
            row(0, 0, 0.25, False),
            row(1, 0, 0.75, False),
        ]
        self.assert_report(
            summarize(rows, bins=1),
            {
                "n": 2,
                "known": 2,
                "unknown": 0,
                "accuracy": 0,
                "coverage": 0,
                "accepted_accuracy": None,
                "unknown_false_acceptance": None,
                "brier": 0.5625,
                "ece": 0,
                "curve": [bucket(2, 0.5, 0.5)],
            },
        )

    def test_single_rejected_unknown(self):
        self.assert_report(
            summarize([row(None, 1, 1.0, False)]),
            {
                "n": 1,
                "known": 0,
                "unknown": 1,
                "accuracy": None,
                "coverage": 0,
                "accepted_accuracy": None,
                "unknown_false_acceptance": 0,
                "brier": 1,
                "ece": 1,
                "curve": [bucket(), bucket(), bucket(), bucket(), bucket(1, 1, 0)],
            },
        )

    def test_perfect_predictions_maximum_bins_and_integer_endpoints(self):
        rows = [row(0, 1, 0), row(0, 0, 1), row(1, 1, 1)]
        self.assert_report(
            summarize(rows, bins=20),
            {
                "n": 3,
                "known": 3,
                "unknown": 0,
                "accuracy": 2 / 3,
                "coverage": 1,
                "accepted_accuracy": 2 / 3,
                "unknown_false_acceptance": None,
                "brier": 0,
                "ece": 0,
                "curve": [bucket(1, 0, 0)]
                + [bucket() for _ in range(18)]
                + [bucket(2, 1, 1)],
            },
        )

    def test_bin_boundaries_and_adjacent_floats(self):
        below = math.nextafter(0.5, 0.0)
        above = math.nextafter(0.5, 1.0)
        almost_one = math.nextafter(1.0, 0.0)
        rows = [
            row(1, 1, below),
            row(0, 1, 0.5),
            row(1, 1, above),
            row(0, 0, 0.75),
            row(None, 1, almost_one),
            row(1, 0, 1.0),
        ]
        self.assert_report(
            summarize(rows, bins=4),
            {
                "n": 6,
                "known": 5,
                "unknown": 1,
                "accuracy": 3 / 5,
                "coverage": 1,
                "accepted_accuracy": 3 / 6,
                "unknown_false_acceptance": 1,
                "brier": (
                    (1 - below) ** 2
                    + 0.25
                    + (1 - above) ** 2
                    + 0.0625
                    + almost_one**2
                    + 1
                ) / 6,
                "ece": (
                    (1 - below)
                    + abs(0.5 + above - 1)
                    + (0.75 + almost_one + 1 - 1)
                ) / 6,
                "curve": [
                    bucket(),
                    bucket(1, below, 1),
                    bucket(2, (0.5 + above) / 2, 0.5),
                    bucket(3, (0.75 + almost_one + 1) / 3, 1 / 3),
                ],
            },
        )

    def test_weighted_ece_and_unrounded_means(self):
        p = 0.123456789012345
        rows = [
            row(1, 1, p),
            row(0, 1, 0.2),
            row(1, 1, 0.3, False),
            row(None, 0, 0.987654321098765),
        ]
        q = rows[-1]["confidence"]
        self.assert_report(
            summarize(rows, bins=3),
            {
                "n": 4,
                "known": 3,
                "unknown": 1,
                "accuracy": 1 / 3,
                "coverage": 3 / 4,
                "accepted_accuracy": 1 / 3,
                "unknown_false_acceptance": 1,
                "brier": ((1 - p) ** 2 + 0.04 + 0.49 + q**2) / 4,
                "ece": (2 - p - 0.2 - 0.3 + q) / 4,
                "curve": [
                    bucket(3, (p + 0.2 + 0.3) / 3, 2 / 3),
                    bucket(),
                    bucket(1, q, 0),
                ],
            },
        )

    def test_acceptance_changes_only_decision_metrics(self):
        rows = [
            row(0, 0, 0.83),
            row(1, 0, 0.77),
            row(None, 1, 0.32),
            row(1, 1, 0.61),
        ]
        original = copy.deepcopy(rows)
        accepted = summarize(rows, bins=7)
        self.assertEqual(rows, original)
        rejected = summarize([dict(item, accepted=False) for item in rows], bins=7)
        for key in ("n", "known", "unknown", "brier", "ece", "curve"):
            self.assertEqual(accepted[key], rejected[key])
        self.assertEqual(accepted["accuracy"], 2 / 3)
        self.assertEqual(accepted["accepted_accuracy"], 0.5)
        self.assertEqual(accepted["unknown_false_acceptance"], 1)
        self.assertEqual(rejected["accuracy"], 0)
        self.assertIsNone(rejected["accepted_accuracy"])
        self.assertEqual(rejected["unknown_false_acceptance"], 0)

    def test_every_valid_bin_count(self):
        for bins in range(1, 21):
            with self.subTest(bins=bins):
                result = summarize([row(1, 1, 1.0)], bins=bins)
                self.assertEqual(
                    result["curve"],
                    [bucket() for _ in range(bins - 1)] + [bucket(1, 1, 1)],
                )

    def test_invalid_rows_container(self):
        for rows in (None, [], (), (row(),), row(), "rows", 1, True, iter([row()])):
            with self.subTest(rows=repr(rows)):
                with self.assertRaises(ValueError):
                    summarize(rows)

    def test_invalid_row_type(self):
        for invalid in (None, 0, True, "row", [], tuple(row().items()), DictSubclass(row())):
            with self.subTest(invalid=repr(invalid)):
                with self.assertRaises(ValueError):
                    summarize([row(), invalid])

    def test_missing_and_extra_keys(self):
        for key in row():
            invalid = row()
            del invalid[key]
            with self.subTest(missing=key):
                with self.assertRaises(ValueError):
                    summarize([invalid])
            invalid["unexpected"] = 0
            with self.subTest(replaced=key):
                with self.assertRaises(ValueError):
                    summarize([row(), invalid])
        for invalid in ({}, dict(row(), extra=None), {**row(), 1: "extra"}):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    summarize([invalid])

    def test_invalid_field_values(self):
        invalid_binary = (
            -1, 2, False, True, 0.0, 1.0, "0", "1", [], {}, IntSubclass(1)
        )
        invalid_values = {
            "truth": invalid_binary,
            "top": invalid_binary + (None,),
            "confidence": (
                None,
                False,
                True,
                -1,
                2,
                10**400,
                math.nextafter(0.0, -math.inf),
                math.nextafter(1.0, math.inf),
                math.nan,
                math.inf,
                -math.inf,
                "0.5",
                0.5 + 0j,
                [],
                {},
                IntSubclass(1),
                FloatSubclass(0.5),
            ),
            "accepted": (None, 0, 1, 0.0, 1.0, "True", "False", [], {}, IntSubclass(1)),
        }
        for field, values in invalid_values.items():
            for value in values:
                with self.subTest(field=field, value=repr(value), kind=type(value)):
                    invalid = row(truth=None, accepted=False)
                    invalid[field] = value
                    with self.assertRaises(ValueError):
                        summarize([row(), invalid, row()])

    def test_invalid_bins(self):
        for bins in (
            -1, 0, 21, 10**100, True, False, 1.0, 5.0, 20.0,
            math.nan, math.inf, None, "5", [], {}, IntSubclass(5),
        ):
            with self.subTest(bins=repr(bins), kind=type(bins)):
                with self.assertRaises(ValueError):
                    summarize([row()], bins=bins)


if __name__ == "__main__":
    unittest.main()
