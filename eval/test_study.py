import copy
import math
import unittest
from unittest.mock import patch

from eval.study import features, train, score


MODES = ("probability", "behavior", "combined")
BASELINE = {"top": 0, "confidence": 0.5, "accepted": True}


def bundle(kind, n=32):
    prompts = []
    for i in range(n):
        a = bytes((0, i, 255)).hex()
        b = bytes((1, i, 254)).hex()
        c = bytes((2, i, 253)).hex()
        if kind == 0:
            row = [[a, math.log(0.99)], [b, math.log(0.01)]]
        elif kind == 1:
            row = [[b, math.log(0.99)], [a, math.log(0.01)]]
        else:
            row = [[a, math.log(0.25)], [b, math.log(0.25)], [c, math.log(0.5)]]
        prompts.append(row)
    bits = [kind] * 12 if kind in (0, 1) else [0, 1] * 6
    return {"p": prompts, "b": bits, "requests": n + 12, "length_stops": 0}


def gallery(n=32):
    return [bundle(0, n), bundle(1, n)]


def training_rows(n=32):
    rows = []
    for truth in (0, 1, None):
        feature = features(bundle(truth, n), gallery(n))
        if feature is None:
            raise AssertionError("Complete synthetic evidence unexpectedly abstained")
        rows.append({
            "p": feature["p"],
            "b": feature["b"],
            "truth": truth,
            "split": "train",
        })
    return rows


def replace_at(obj, path, value):
    for key in path[:-1]:
        obj = obj[key]
    obj[path[-1]] = value


class GalleryTests(unittest.TestCase):
    def test_end_to_end_known_and_unknown(self):
        rows = training_rows()
        original = copy.deepcopy(rows)
        models = train(rows)
        self.assertEqual(rows, original)
        self.assertEqual(set(models), set(MODES))
        for mode in MODES:
            self.assertEqual(set(models[mode]), {"w", "s", "threshold"})
        saved_models = copy.deepcopy(models)

        for n in (32, 64):
            for truth in (0, 1, None):
                with self.subTest(n=n, truth=truth):
                    target = bundle(truth, n)
                    refs = gallery(n)
                    original_inputs = copy.deepcopy((target, refs))
                    feature = features(target, refs)
                    self.assertEqual((target, refs), original_inputs)
                    self.assertIsNotNone(feature)
                    self.assertEqual(set(feature), {"p", "b", "used"})
                    self.assertEqual(feature["used"], n)
                    for channel in ("p", "b"):
                        distances = feature[channel]
                        self.assertEqual(len(distances), 2)
                        if truth is None:
                            self.assertAlmostEqual(distances[0], distances[1])
                        else:
                            self.assertAlmostEqual(distances[truth], 0.0)
                            self.assertGreater(distances[1 - truth], distances[truth])

                    saved_feature = copy.deepcopy(feature)
                    result = score(models, feature)
                    self.assertEqual(feature, saved_feature)
                    self.assertEqual(models, saved_models)
                    self.assertEqual(set(result), set(MODES) | {"tokenizer"})
                    self.assertEqual(result["tokenizer"], BASELINE)
                    self.assertIs(result["tokenizer"]["accepted"], True)
                    self.assertIs(type(result["tokenizer"]["top"]), int)
                    for mode in MODES:
                        prediction = result[mode]
                        self.assertEqual(set(prediction), {"top", "confidence", "accepted"})
                        self.assertIs(type(prediction["top"]), int)
                        self.assertIn(prediction["top"], (0, 1))
                        self.assertTrue(math.isfinite(prediction["confidence"]))
                        self.assertGreaterEqual(prediction["confidence"], 0.0)
                        self.assertLessEqual(prediction["confidence"], 1.0)
                        if truth is None:
                            self.assertIs(prediction["accepted"], False)
                        else:
                            self.assertIs(prediction["accepted"], True)
                            self.assertEqual(prediction["top"], truth)

    def test_reference_order_changes_identity_but_not_baseline(self):
        models = train(training_rows())
        target = bundle(0)
        refs = gallery()
        forward = features(target, refs)
        backward = features(target, list(reversed(refs)))
        for channel in ("p", "b"):
            self.assertEqual(backward[channel], list(reversed(forward[channel])))
        result = score(models, backward)
        for mode in MODES:
            self.assertEqual(result[mode]["top"], 1)
            self.assertIs(result[mode]["accepted"], True)
        self.assertEqual(result["tokenizer"], BASELINE)

    def test_baseline_is_independent_across_calls(self):
        models = train(training_rows())
        feature = features(bundle(1), gallery())
        first = score(models, feature)
        first["tokenizer"]["top"] = 1
        first["tokenizer"]["accepted"] = False
        self.assertEqual(score(models, feature)["tokenizer"], BASELINE)


class EvidenceTests(unittest.TestCase):
    def test_intersection_and_original_half_boundary(self):
        for n in (32, 64):
            for remaining in (0, n // 2 - 1, n // 2, n // 2 + 1, n):
                with self.subTest(n=n, remaining=remaining):
                    target = bundle(0, n)
                    refs = gallery(n)
                    inputs = [target] + refs
                    for i in range(n - remaining):
                        inputs[i % 3]["p"][i] = []
                    saved = copy.deepcopy(inputs)
                    result = features(target, refs)
                    self.assertEqual(inputs, saved)
                    if remaining < n // 2:
                        self.assertIsNone(result)
                    else:
                        self.assertIsNotNone(result)
                        self.assertEqual(result["used"], remaining)
                        self.assertAlmostEqual(result["p"][0], 0.0)
                        self.assertAlmostEqual(result["b"][0], 0.0)

    def test_empty_evidence_in_any_one_bundle(self):
        for index in range(3):
            with self.subTest(index=index):
                inputs = [bundle(0)] + gallery()
                inputs[index]["p"] = [[] for _ in range(32)]
                self.assertIsNone(features(inputs[0], inputs[1:]))

    def test_distance_adapter_preserves_alignment_and_decodes_bytes(self):
        target = bundle(1)
        refs = gallery()
        inputs = [target] + refs
        for item, index in zip(inputs, (2, 7, 19)):
            item["p"][index] = []
        target["length_stops"] = 12
        refs[0]["length_stops"] = 6
        expected = []
        for item in inputs:
            expected.append({
                "p": [
                    [(bytes.fromhex(token), lp) for token, lp in row]
                    for i, row in enumerate(item["p"]) if i not in (2, 7, 19)
                ],
                "b": item["b"][:],
            })
        result = {"p": [0.6, 0.1], "b": [0.9, 0.0], "used": 29}
        with patch("eval.matched.distances", return_value=result) as distances:
            with patch("eval.study.distances", distances, create=True):
                actual = features(target, refs)
        distances.assert_called_once_with(expected[0], expected[1:], compatible=True)
        self.assertEqual(actual, result)

    def test_distance_abstention_and_used_count(self):
        for n in (32, 64):
            for used in (None, 0, n // 2 - 1, n // 2):
                with self.subTest(n=n, used=used):
                    target = bundle(0, n)
                    target["p"][0] = []
                    returned = None if used is None else {
                        "p": [0.0, 0.8], "b": [0.0, 1.0], "used": used,
                    }
                    with patch("eval.matched.distances", return_value=returned) as distances:
                        with patch("eval.study.distances", distances, create=True):
                            actual = features(target, gallery(n))
                    self.assertEqual(distances.call_count, 1)
                    if used is None or used < n // 2:
                        self.assertIsNone(actual)
                    else:
                        self.assertEqual(actual, returned)

    def test_valid_token_and_mass_boundaries(self):
        cases = [
            [["00", 0.0]],
            [["ff" * 4096, -0.0]],
            [["00", -10000.0]],
            [[f"{i:02x}", math.log(0.2)] for i in range(5)],
            [["00", 0.0], ["01", math.log(5e-11)]],
        ]
        for row in cases:
            with self.subTest(token_length=len(row[0][0]), count=len(row)):
                target = bundle(0)
                target["p"][0] = row
                target["length_stops"] = 12
                result = features(target, gallery())
                self.assertIsNotNone(result)

    def test_invalid_bundle_shape_and_values(self):
        cases = [
            (("p",), None),
            (("p",), tuple(bundle(0)["p"])),
            (("p",), []),
            (("p", 0), None),
            (("p", 0), (["00", 0.0],)),
            (("p", 0), [[f"{i:02x}", -3.0] for i in range(6)]),
            (("p", 0), [["00", -1.0], ["00", -2.0]]),
            (("p", 0), [["00", 0.0], ["01", math.log(2e-10)]]),
            (("p", 0), [["00", -0.1], ["01", -0.1]]),
            (("p", 0, 0), []),
            (("p", 0, 0), ["00"]),
            (("p", 0, 0), ["00", -1.0, 0]),
            (("p", 0, 0), ("00", -1.0)),
            (("p", 0, 0), None),
            (("b",), [0] * 11),
            (("b",), [0] * 13),
            (("b",), (0,) * 12),
            (("b",), None),
            (("requests",), 43),
            (("requests",), 45),
            (("requests",), 44.0),
            (("requests",), True),
            (("length_stops",), -1),
            (("length_stops",), 13),
            (("length_stops",), 0.0),
            (("length_stops",), False),
        ]
        for token in ("", "0", "abc", "AB", "aF", "gg", "00 01", "01\n",
                      "0x01", "é0", "aa" * 4097, b"00", 0, None, True):
            cases.append((("p", 0, 0, 0), token))
        for lp in (True, False, 0, -1, 1e-15, math.inf, -math.inf, math.nan, "0", None):
            cases.append((("p", 0, 0, 1), lp))
        for bit in (True, False, -1, 2, 0.0, "1", None):
            cases.append((("b", 3), bit))
        for index in range(3):
            for path, value in cases:
                with self.subTest(index=index, path=path, value=repr(value)[:60]):
                    inputs = [bundle(0)] + gallery()
                    replace_at(inputs[index], path, value)
                    with self.assertRaises(ValueError):
                        features(inputs[0], inputs[1:])

    def test_exact_keys_and_no_metadata_leakage(self):
        for index in range(3):
            for key in ("p", "b", "requests", "length_stops", "truth", "split", "id"):
                with self.subTest(index=index, key=key):
                    inputs = [bundle(0)] + gallery()
                    item = inputs[index]
                    if key in item:
                        del item[key]
                    else:
                        item[key] = 0
                    with self.assertRaises(ValueError):
                        features(inputs[0], inputs[1:])

    def test_invalid_lengths_even_when_request_count_matches(self):
        for n in (0, 1, 16, 31, 33, 48, 63, 65):
            with self.subTest(n=n):
                with self.assertRaises(ValueError):
                    features(bundle(0, n), gallery(n))
        for index in range(3):
            with self.subTest(index=index):
                inputs = [bundle(0)] + gallery()
                inputs[index] = bundle(0, 64)
                with self.assertRaises(ValueError):
                    features(inputs[0], inputs[1:])

    def test_invalid_containers(self):
        for refs in (None, [], [bundle(0)], gallery() + [bundle(1)],
                     tuple(gallery()), [None, bundle(0)], [bundle(0), []], {}):
            with self.subTest(ref_type=type(refs), size=len(refs) if refs is not None else None):
                with self.assertRaises(ValueError):
                    features(bundle(0), refs)
        for target in (None, [], "target", 0):
            with self.subTest(target=target):
                with self.assertRaises(ValueError):
                    features(target, gallery())

    def test_abstention_does_not_hide_malformed_evidence(self):
        target = bundle(0)
        target["p"] = [[] for _ in range(32)]
        refs = gallery()
        refs[1]["p"][-1] = [["FF", 0.0]]
        with self.assertRaises(ValueError):
            features(target, refs)
        target = bundle(0)
        refs = gallery()
        refs[0]["p"][4] = []
        target["p"][4] = [["00", math.nan]]
        with self.assertRaises(ValueError):
            features(target, refs)


class CalibrationTests(unittest.TestCase):
    def setUp(self):
        self.rows = training_rows()

    def test_each_model_fits_only_training_distances(self):
        from eval.calibrate import fit

        rows = [self.rows[2], self.rows[0], self.rows[1]]
        expected = {mode: fit(copy.deepcopy(rows), mode) for mode in MODES}
        self.assertEqual(train(rows), expected)

    def test_reject_wrong_class_counts_and_splits(self):
        for rows in ([], self.rows[:2], self.rows + self.rows[:1], None):
            with self.subTest(size=len(rows) if rows is not None else None):
                with self.assertRaises(ValueError):
                    train(rows)
        for index in range(3):
            for truth in (0, 1, None, True, False, 0.0, 1.0, -1, 2, "0", "unknown"):
                if type(truth) is type(self.rows[index]["truth"]) and truth == self.rows[index]["truth"]:
                    continue
                with self.subTest(index=index, truth=truth):
                    rows = copy.deepcopy(self.rows)
                    rows[index]["truth"] = truth
                    with self.assertRaises(ValueError):
                        train(rows)
            for split in ("test", "validation", "holdout", "Train", "", None, True):
                with self.subTest(index=index, split=split):
                    rows = copy.deepcopy(self.rows)
                    rows[index]["split"] = split
                    with self.assertRaises(ValueError):
                        train(rows)

    def test_reject_missing_and_extra_training_fields(self):
        for key in ("p", "b", "truth", "split", "used", "requests", "label", "id"):
            with self.subTest(key=key):
                rows = copy.deepcopy(self.rows)
                if key in rows[0]:
                    del rows[0][key]
                else:
                    rows[0][key] = 32
                with self.assertRaises(ValueError):
                    train(rows)
        for bad in (None, [], 0):
            with self.subTest(bad=bad):
                rows = copy.deepcopy(self.rows)
                rows[1] = bad
                with self.assertRaises(ValueError):
                    train(rows)

    def test_invalid_distances_in_training_and_scoring(self):
        models = train(self.rows)
        feature = features(bundle(0), gallery())
        for channel in ("p", "b"):
            for bad in (None, [], [0.0], [0.0, 0.1, 0.2], [True, 0.0],
                        [0.0, False], [-0.01, 0.0], [math.nan, 0.0],
                        [0.0, math.inf], [-math.inf, 0.0], ["0", 0.0], [None, 0.0]):
                with self.subTest(channel=channel, bad=bad):
                    rows = copy.deepcopy(self.rows)
                    rows[2][channel] = bad
                    with self.assertRaises(ValueError):
                        train(rows)
                    invalid = copy.deepcopy(feature)
                    invalid[channel] = bad
                    with self.assertRaises(ValueError):
                        score(models, invalid)

    def test_score_matches_predict_without_labels(self):
        from eval.calibrate import predict

        models = train(self.rows)
        for truth in (0, 1, None):
            feature = features(bundle(truth), gallery())
            expected = {
                mode: predict(models[mode], feature["p"], feature["b"])
                for mode in MODES
            }
            expected["tokenizer"] = BASELINE
            self.assertEqual(score(models, feature), expected)

    def test_reject_abstentions_and_feature_leakage(self):
        models = train(self.rows)
        feature = features(bundle(0), gallery())
        for bad in (None, {}, [], False, self.rows[0]):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    score(models, bad)
        for key in ("p", "b", "used", "truth", "split", "label", "tokenizer", "requests"):
            with self.subTest(key=key):
                invalid = copy.deepcopy(feature)
                if key in invalid:
                    del invalid[key]
                else:
                    invalid[key] = 0
                with self.assertRaises(ValueError):
                    score(models, invalid)
        for used in (None, True, False, -1, 0, 15, 65, 32.0, "32"):
            with self.subTest(used=used):
                invalid = dict(feature, used=used)
                with self.assertRaises(ValueError):
                    score(models, invalid)

    def test_reject_missing_modes_and_extra_models(self):
        models = train(self.rows)
        feature = features(bundle(0), gallery())
        for mode in MODES + ("tokenizer", "truth", "extra"):
            with self.subTest(mode=mode):
                invalid = copy.deepcopy(models)
                if mode in invalid:
                    del invalid[mode]
                else:
                    invalid[mode] = copy.deepcopy(models["combined"])
                with self.assertRaises(ValueError):
                    score(invalid, feature)
        for bad in (None, [], {}, False):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    score(bad, feature)

    def test_reject_malformed_models(self):
        models = train(self.rows)
        feature = features(bundle(0), gallery())
        for mode in MODES:
            for field in ("w", "s", "threshold", "truth", "split", "extra"):
                with self.subTest(mode=mode, field=field):
                    invalid = copy.deepcopy(models)
                    model = invalid[mode]
                    if field in model:
                        del model[field]
                    else:
                        model[field] = 0
                    with self.assertRaises(ValueError):
                        score(invalid, feature)
            for field in ("w", "s", "threshold"):
                for value in (None, True, False, math.nan, math.inf, -math.inf, "0"):
                    with self.subTest(mode=mode, field=field, value=value):
                        invalid = copy.deepcopy(models)
                        invalid[mode][field] = value
                        with self.assertRaises(ValueError):
                            score(invalid, feature)
            for bad in (None, [], 0):
                with self.subTest(mode=mode, bad=bad):
                    invalid = copy.deepcopy(models)
                    invalid[mode] = bad
                    with self.assertRaises(ValueError):
                        score(invalid, feature)


if __name__ == "__main__":
    unittest.main()
