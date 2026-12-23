import unittest
from copy import deepcopy
from itertools import permutations
from math import inf, nan
from unittest.mock import patch

from eval.replication_metrics import metrics
from eval.reliability import summarize


def prediction(top, accepted=True, confidence=0.8):
    return {
        "top": top,
        "accepted": accepted,
        "confidence": confidence,
    }


def make_rows(zero=None, one=None, unknown=None):
    return [
        {"truth": 0, "prediction": zero},
        {"truth": 1, "prediction": one},
        {"truth": None, "prediction": unknown},
    ]


class TestReplicationMetrics(unittest.TestCase):
    def assert_metrics(
        self,
        rows,
        *,
        top1,
        top3,
        accuracy,
        coverage,
        accepted_accuracy,
        unknown_rejected,
        valid_n,
    ):
        result = metrics(rows)
        self.assertIsInstance(result, dict)
        self.assertEqual(
            set(result),
            {
                "top1",
                "top3",
                "accuracy",
                "coverage",
                "accepted_accuracy",
                "unknown_rejected",
                "valid_n",
                "reliability5",
                "reliability10",
            },
        )

        for key, expected in (
            ("top1", top1),
            ("top3", top3),
            ("accuracy", accuracy),
            ("coverage", coverage),
            ("accepted_accuracy", accepted_accuracy),
        ):
            with self.subTest(metric=key):
                if expected is None:
                    self.assertIsNone(result[key])
                else:
                    self.assertNotIsInstance(result[key], bool)
                    self.assertAlmostEqual(result[key], expected)

        self.assertIs(result["unknown_rejected"], unknown_rejected)
        self.assertIs(type(result["valid_n"]), int)
        self.assertEqual(result["valid_n"], valid_n)

        valid = [
            {
                "truth": row["truth"],
                "top": row["prediction"]["top"],
                "confidence": row["prediction"]["confidence"],
                "accepted": row["prediction"]["accepted"],
            }
            for row in rows
            if row["prediction"] is not None
        ]
        for bins in (5, 10):
            with self.subTest(bins=bins):
                actual = result[f"reliability{bins}"]
                if valid:
                    expected = summarize(deepcopy(valid), bins)
                    self.assertEqual(actual, expected)
                    for field in ("n", "ece", "brier", "curve"):
                        self.assertIn(field, actual)
                else:
                    self.assertIsNone(actual)

    def test_all_missing(self):
        self.assert_metrics(
            make_rows(),
            top1=0,
            top3=0,
            accuracy=0,
            coverage=0,
            accepted_accuracy=None,
            unknown_rejected=True,
            valid_n=0,
        )

    def test_perfect_known_missing_unknown(self):
        self.assert_metrics(
            make_rows(prediction(0), prediction(1)),
            top1=1,
            top3=1,
            accuracy=1,
            coverage=2 / 3,
            accepted_accuracy=1,
            unknown_rejected=True,
            valid_n=2,
        )

    def test_all_accepted_including_unknown(self):
        self.assert_metrics(
            make_rows(
                prediction(0, True, 1),
                prediction(1, True, 0.9),
                prediction(0, True, 0.6),
            ),
            top1=1,
            top3=1,
            accuracy=1,
            coverage=1,
            accepted_accuracy=2 / 3,
            unknown_rejected=False,
            valid_n=3,
        )

    def test_all_rejected_with_correct_known_predictions(self):
        self.assert_metrics(
            make_rows(
                prediction(0, False, 0.3),
                prediction(1, False, 0.4),
                prediction(1, False, 0.2),
            ),
            top1=1,
            top3=1,
            accuracy=0,
            coverage=0,
            accepted_accuracy=None,
            unknown_rejected=True,
            valid_n=3,
        )

    def test_wrong_known_predictions_still_count_as_evidence(self):
        self.assert_metrics(
            make_rows(
                prediction(1, True, 0.99),
                prediction(0, True, 0.95),
                prediction(0, False, 0.1),
            ),
            top1=0,
            top3=1,
            accuracy=0,
            coverage=2 / 3,
            accepted_accuracy=0,
            unknown_rejected=True,
            valid_n=3,
        )

    def test_rejected_correct_and_accepted_wrong(self):
        self.assert_metrics(
            make_rows(
                prediction(0, False, 0.2),
                prediction(0, True, 0.8),
            ),
            top1=0.5,
            top3=1,
            accuracy=0,
            coverage=1 / 3,
            accepted_accuracy=0,
            unknown_rejected=True,
            valid_n=2,
        )

    def test_missing_known_and_accepted_unknown(self):
        self.assert_metrics(
            make_rows(
                None,
                prediction(1, True, 0.75),
                prediction(1, True, 0.9),
            ),
            top1=0.5,
            top3=0.5,
            accuracy=0.5,
            coverage=2 / 3,
            accepted_accuracy=0.5,
            unknown_rejected=False,
            valid_n=2,
        )

    def test_unknown_only_accepted(self):
        self.assert_metrics(
            make_rows(unknown=prediction(0, True, 1.0)),
            top1=0,
            top3=0,
            accuracy=0,
            coverage=1 / 3,
            accepted_accuracy=0,
            unknown_rejected=False,
            valid_n=1,
        )

    def test_unknown_only_rejected(self):
        self.assert_metrics(
            make_rows(unknown=prediction(1, False, 0.0)),
            top1=0,
            top3=0,
            accuracy=0,
            coverage=0,
            accepted_accuracy=None,
            unknown_rejected=True,
            valid_n=1,
        )

    def test_one_rejected_known_only(self):
        self.assert_metrics(
            make_rows(prediction(0, False, 0.5)),
            top1=0.5,
            top3=0.5,
            accuracy=0,
            coverage=0,
            accepted_accuracy=None,
            unknown_rejected=True,
            valid_n=1,
        )

    def test_mixed_correctness_and_acceptance(self):
        self.assert_metrics(
            make_rows(
                prediction(0, True, 0.2),
                prediction(0, True, 0.8),
                prediction(1, False, 0.9),
            ),
            top1=0.5,
            top3=1,
            accuracy=0.5,
            coverage=2 / 3,
            accepted_accuracy=0.5,
            unknown_rejected=True,
            valid_n=3,
        )

    def test_truth_order_does_not_determine_class(self):
        rows = make_rows(
            prediction(0, True, 0.8),
            prediction(0, False, 0.4),
            prediction(1, True, 0.6),
        )
        for ordered in permutations(rows):
            with self.subTest(order=[row["truth"] for row in ordered]):
                self.assert_metrics(
                    deepcopy(list(ordered)),
                    top1=0.5,
                    top3=1,
                    accuracy=0.5,
                    coverage=2 / 3,
                    accepted_accuracy=0.5,
                    unknown_rejected=False,
                    valid_n=3,
                )

    def test_confidence_endpoints_and_bin_boundaries(self):
        for confidence in (
            0,
            1,
            0.0,
            -0.0,
            1.0,
            0.1,
            0.2,
            0.3,
            0.4,
            0.5,
            0.6,
            0.7,
            0.8,
            0.9,
            1e-300,
            0.9999999999999999,
        ):
            with self.subTest(confidence=confidence):
                self.assert_metrics(
                    make_rows(
                        prediction(0, True, confidence),
                        prediction(1, False, confidence),
                        prediction(0, False, confidence),
                    ),
                    top1=1,
                    top3=1,
                    accuracy=0.5,
                    coverage=1 / 3,
                    accepted_accuracy=1,
                    unknown_rejected=True,
                    valid_n=3,
                )

    def test_reliability_receives_only_nonmissing_flat_rows(self):
        rows = make_rows(
            prediction(1, False, 0.25),
            None,
            prediction(0, True, 0.875),
        )
        expected_rows = [
            {"truth": 0, "top": 1, "confidence": 0.25, "accepted": False},
            {"truth": None, "top": 0, "confidence": 0.875, "accepted": True},
        ]
        calls = []
        summaries = {
            bins: {
                "n": 2,
                "ece": 0.125,
                "brier": 0.375,
                "curve": [{"bin": bins}],
                "extra_field": bins,
            }
            for bins in (5, 10)
        }

        def fake_summarize(records, bins):
            self.assertIsInstance(records, list)
            calls.append((deepcopy(records), bins))
            return summaries[bins]

        with (
            patch("eval.reliability.summarize", new=fake_summarize),
            patch(
                "eval.replication_metrics.summarize",
                new=fake_summarize,
                create=True,
            ),
        ):
            result = metrics(rows)

        self.assertEqual(len(calls), 2)
        self.assertCountEqual([bins for _, bins in calls], [5, 10])
        for records, bins in calls:
            with self.subTest(bins=bins):
                self.assertCountEqual(records, expected_rows)
                self.assertEqual(result[f"reliability{bins}"], summaries[bins])

    def test_no_reliability_call_without_evidence(self):
        def unexpected_summarize(*args, **kwargs):
            self.fail("summarize called without valid predictions")

        with (
            patch("eval.reliability.summarize", new=unexpected_summarize),
            patch(
                "eval.replication_metrics.summarize",
                new=unexpected_summarize,
                create=True,
            ),
        ):
            result = metrics(make_rows())

        self.assertIsNone(result["reliability5"])
        self.assertIsNone(result["reliability10"])


class TestReplicationMetricsValidation(unittest.TestCase):
    def assert_invalid(self, rows):
        with self.assertRaises(ValueError):
            metrics(rows)

    def test_invalid_outer_inputs(self):
        for rows in (None, True, 0, 3.0, "", "abc", {}, {0: {}, 1: {}, 2: {}}):
            with self.subTest(rows=rows):
                self.assert_invalid(rows)

    def test_wrong_row_count(self):
        rows = make_rows()
        for invalid in ([], rows[:1], rows[:2], rows + [deepcopy(rows[0])]):
            with self.subTest(count=len(invalid)):
                self.assert_invalid(invalid)

    def test_invalid_row_types(self):
        for index in range(3):
            for value in (None, True, 0, 1.0, "row", [], (), object()):
                with self.subTest(index=index, value=value):
                    rows = make_rows()
                    rows[index] = value
                    self.assert_invalid(rows)

    def test_missing_row_fields(self):
        for index in range(3):
            for field in ("truth", "prediction"):
                with self.subTest(index=index, field=field):
                    rows = make_rows()
                    del rows[index][field]
                    self.assert_invalid(rows)

    def test_extra_row_fields(self):
        for index in range(3):
            with self.subTest(index=index):
                rows = make_rows()
                rows[index]["extra"] = None
                self.assert_invalid(rows)

    def test_duplicate_or_missing_truth_classes(self):
        for truths in (
            (0, 0, None),
            (1, 1, None),
            (0, 1, 0),
            (1, 0, 1),
            (None, None, 0),
            (None, 1, None),
            (None, None, None),
            (0, 0, 0),
            (1, 1, 1),
        ):
            with self.subTest(truths=truths):
                self.assert_invalid(
                    [{"truth": truth, "prediction": None} for truth in truths]
                )

    def test_invalid_truth_types_and_classes(self):
        class IntSubclass(int):
            pass

        for index in range(3):
            for value in (
                False,
                True,
                0.0,
                1.0,
                IntSubclass(0),
                IntSubclass(1),
                -1,
                2,
                "0",
                "1",
                "None",
                nan,
                inf,
                [],
                {},
            ):
                with self.subTest(index=index, value=value, kind=type(value)):
                    rows = make_rows()
                    rows[index]["truth"] = value
                    self.assert_invalid(rows)

    def test_invalid_prediction_types(self):
        for index in range(3):
            for value in (False, True, 0, 1, 0.5, "", "missing", [], (), object()):
                with self.subTest(index=index, value=value):
                    rows = make_rows()
                    rows[index]["prediction"] = value
                    self.assert_invalid(rows)

    def test_empty_prediction_is_not_missing_evidence(self):
        for index in range(3):
            with self.subTest(index=index):
                rows = make_rows()
                rows[index]["prediction"] = {}
                self.assert_invalid(rows)

    def test_missing_prediction_fields(self):
        for index in range(3):
            for field in ("top", "accepted", "confidence"):
                with self.subTest(index=index, field=field):
                    rows = make_rows()
                    pred = prediction(0)
                    del pred[field]
                    rows[index]["prediction"] = pred
                    self.assert_invalid(rows)

    def test_extra_prediction_fields(self):
        for index in range(3):
            for field in ("truth", "extra", "top3"):
                with self.subTest(index=index, field=field):
                    rows = make_rows()
                    pred = prediction(1)
                    pred[field] = None
                    rows[index]["prediction"] = pred
                    self.assert_invalid(rows)

    def test_invalid_top_types_and_classes(self):
        class IntSubclass(int):
            pass

        for index in range(3):
            for value in (
                None,
                False,
                True,
                0.0,
                1.0,
                IntSubclass(0),
                IntSubclass(1),
                -1,
                2,
                "0",
                "1",
                nan,
                inf,
                [],
                {},
            ):
                with self.subTest(index=index, value=value, kind=type(value)):
                    rows = make_rows()
                    rows[index]["prediction"] = prediction(value, False)
                    self.assert_invalid(rows)

    def test_accepted_must_be_bool(self):
        for index in range(3):
            for value in (None, 0, 1, -1, 0.0, 1.0, "", "true", "false", [], {}):
                with self.subTest(index=index, value=value):
                    rows = make_rows()
                    rows[index]["prediction"] = prediction(0, value)
                    self.assert_invalid(rows)

    def test_invalid_confidence_types(self):
        for index in range(3):
            for value in (
                None,
                False,
                True,
                "0",
                "0.5",
                "1",
                "",
                0.5 + 0j,
                [],
                {},
                object(),
            ):
                with self.subTest(index=index, value=value):
                    rows = make_rows()
                    rows[index]["prediction"] = prediction(1, False, value)
                    self.assert_invalid(rows)

    def test_nonfinite_and_out_of_range_confidence(self):
        for index in range(3):
            for value in (
                nan,
                inf,
                -inf,
                -1,
                2,
                -1e-300,
                1.0000000000000002,
                10**400,
                -(10**400),
            ):
                with self.subTest(index=index, value=value):
                    rows = make_rows()
                    rows[index]["prediction"] = prediction(0, True, value)
                    self.assert_invalid(rows)


if __name__ == "__main__":
    unittest.main()
