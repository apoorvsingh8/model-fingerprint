import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import math
import unittest
from copy import deepcopy

from identify.signal_wire import top_bytes


def candidate(octets=None, logprob=-1.0):
    return {
        "bytes": [65] if octets is None else octets,
        "logprob": logprob,
    }


def response(*candidates):
    return {
        "choices": [
            {
                "finish_reason": "stop",
                "logprobs": {
                    "content": [
                        {"top_logprobs": list(candidates) if candidates else [candidate()]}
                    ]
                },
            }
        ]
    }


class DictSubclass(dict):
    pass


class IntSubclass(int):
    pass


class TopBytesTests(unittest.TestCase):
    def assert_malformed(self, data):
        with self.assertRaises(ValueError) as caught:
            top_bytes(data)
        error = caught.exception
        self.assertEqual(len(error.args), 1)
        self.assertIs(type(error.args[0]), str)
        self.assertTrue(str(error).strip())
        self.assertNotIn("SYNTHETIC_PRIVATE_MARKER", str(error))
        return str(error)

    def assert_result(self, data, expected):
        result = top_bytes(data)
        self.assertIs(type(result), list)
        self.assertEqual(result, expected)
        for pair in result:
            self.assertIs(type(pair), list)
            self.assertEqual(len(pair), 2)
            self.assertIs(type(pair[0]), str)
            self.assertIs(type(pair[1]), float)

    def test_order_hex_and_numeric_conversion(self):
        data = response(
            candidate([0, 1, 10, 15, 16, 127, 128, 255], -4),
            candidate([255], -1.25),
            candidate([65, 0], -3),
        )
        self.assert_result(
            data,
            [["00010a0f107f80ff", -4.0], ["ff", -1.25], ["4100", -3.0]],
        )

    def test_finish_reasons(self):
        for reason in ("stop", "length"):
            with self.subTest(reason=reason):
                data = response(candidate([0], 0))
                data["choices"][0]["finish_reason"] = reason
                self.assert_result(data, [["00", 0.0]])

    def test_ignored_fields_and_arbitrary_binary_data(self):
        item = candidate([255, 254, 192, 0], -0.0)
        item.update(token="different", id=123, token_id=456, extra={"error": True})
        data = response(item)
        data.update(id="synthetic", usage=None, extra=[])
        choice = data["choices"][0]
        choice.update(index=99, message={"content": "different"})
        choice["logprobs"]["refusal"] = None
        choice["logprobs"]["content"][0].update(
            token="different", bytes=[42], logprob=1, error="ignored"
        )
        self.assert_result(data, [["fffec000", -0.0]])

    def test_missing_and_null_logprobs(self):
        for reason in ("stop", "length"):
            for missing in (True, False):
                with self.subTest(reason=reason, missing=missing):
                    choice = {"finish_reason": reason}
                    if not missing:
                        choice["logprobs"] = None
                    self.assertIsNone(top_bytes({"choices": [choice]}))

    def test_invalid_root(self):
        for data in (None, False, 0, 1.5, "", [], [response()], {}):
            with self.subTest(data=data):
                self.assert_malformed(data)

    def test_invalid_choices(self):
        choice = response()["choices"][0]
        for choices in (
            None,
            False,
            1,
            "x",
            {},
            (choice,),
            [],
            [choice, deepcopy(choice)],
            [None],
            [False],
            [1],
            ["x"],
            [[]],
            [{}],
        ):
            with self.subTest(choices=choices):
                self.assert_malformed({"choices": choices})

    def test_error_keys_rejected_even_when_falsey_or_logprobs_absent(self):
        for location in ("root", "choice"):
            for key in ("error", "errors"):
                for value in (None, False, 0, "", [], {}, "SYNTHETIC_PRIVATE_MARKER"):
                    for mode in ("present", "missing", "null"):
                        with self.subTest(
                            location=location, key=key, value=value, mode=mode
                        ):
                            data = response()
                            choice = data["choices"][0]
                            if mode == "missing":
                                del choice["logprobs"]
                            elif mode == "null":
                                choice["logprobs"] = None
                            target = data if location == "root" else choice
                            target[key] = value
                            self.assert_malformed(data)

    def test_invalid_finish_reason_even_without_logprobs(self):
        for reason in (
            None,
            False,
            0,
            "",
            "STOP",
            "stop ",
            "tool_calls",
            "content_filter",
            [],
            {},
        ):
            for mode in ("present", "missing", "null"):
                with self.subTest(reason=reason, mode=mode):
                    data = response()
                    choice = data["choices"][0]
                    choice["finish_reason"] = reason
                    if mode == "missing":
                        del choice["logprobs"]
                    elif mode == "null":
                        choice["logprobs"] = None
                    self.assert_malformed(data)

    def test_missing_finish_reason(self):
        for choice in ({}, {"logprobs": None}, response()["choices"][0]):
            choice.pop("finish_reason", None)
            with self.subTest(choice=choice):
                self.assert_malformed({"choices": [choice]})

    def test_invalid_logprobs(self):
        for value in (False, True, 0, 1, "", "x", [], [{}], {}):
            with self.subTest(value=value):
                data = response()
                data["choices"][0]["logprobs"] = value
                self.assert_malformed(data)

    def test_invalid_content(self):
        entry = {"top_logprobs": [candidate()]}
        for value in (
            None,
            False,
            0,
            "",
            {},
            (entry,),
            [],
            [entry, deepcopy(entry)],
            [None],
            [False],
            [0],
            ["x"],
            [[]],
            [{}],
            [{"bytes": [65], "logprob": -1, "token": "A"}],
        ):
            with self.subTest(value=value):
                data = response()
                data["choices"][0]["logprobs"]["content"] = value
                self.assert_malformed(data)

    def test_invalid_top_logprobs(self):
        for value in (
            None,
            False,
            0,
            "",
            {},
            (candidate(),),
            [],
            [candidate([i], -10) for i in range(6)],
        ):
            with self.subTest(value=value):
                data = response()
                data["choices"][0]["logprobs"]["content"][0]["top_logprobs"] = value
                self.assert_malformed(data)

    def test_five_candidates(self):
        items = [candidate([i], -2) for i in (5, 3, 1, 4, 2)]
        self.assert_result(
            response(*items),
            [["05", -2.0], ["03", -2.0], ["01", -2.0], ["04", -2.0], ["02", -2.0]],
        )

    def test_invalid_candidate_in_any_position(self):
        for invalid in (None, False, 0, "x", [], {}, DictSubclass(candidate([99], -5))):
            for index in range(5):
                with self.subTest(invalid=invalid, index=index):
                    items = [candidate([i], -5) for i in range(5)]
                    items[index] = invalid
                    self.assert_malformed(response(*items))

    def test_never_falls_back_to_token_or_id(self):
        for fields in (
            {"token": "A"},
            {"id": 65},
            {"token_id": 65},
            {"token": "A", "id": 65, "token_id": 65},
        ):
            for mode in ("missing", "null", "empty", "invalid"):
                with self.subTest(fields=fields, mode=mode):
                    item = {"logprob": -1, **fields}
                    if mode != "missing":
                        item["bytes"] = {"null": None, "empty": [], "invalid": [256]}[
                            mode
                        ]
                    self.assert_malformed(response(item))

    def test_invalid_bytes_container(self):
        for value in (None, False, 0, 65, "A", "41", b"A", bytearray(b"A"), {}, (65,), []):
            with self.subTest(value=value):
                item = candidate()
                item["bytes"] = value
                self.assert_malformed(response(item))

    def test_invalid_octets(self):
        for value in (
            -1,
            256,
            10**100,
            True,
            False,
            0.0,
            65.0,
            1.5,
            float("nan"),
            float("inf"),
            "65",
            None,
            [],
            {},
            IntSubclass(65),
        ):
            for index in range(3):
                with self.subTest(value=value, index=index):
                    octets = [0, 128, 255]
                    octets[index] = value
                    self.assert_malformed(response(candidate(octets)))

    def test_byte_length_boundaries(self):
        octets = list(range(256)) * 16
        self.assert_result(response(candidate(octets)), [[bytes(octets).hex(), -1.0]])
        self.assert_malformed(response(candidate(octets + [0])))

    def test_missing_logprob(self):
        self.assert_malformed(response({"bytes": [65], "token": "A", "id": 65}))

    def test_invalid_logprob(self):
        for value in (
            None,
            True,
            False,
            "",
            "-1",
            1,
            0.01,
            math.nextafter(0.0, 1.0),
            float("nan"),
            float("inf"),
            float("-inf"),
            [],
            {},
            complex(-1, 0),
        ):
            with self.subTest(value=value):
                self.assert_malformed(response(candidate([1], value)))

    def test_finite_extreme_negative_logprobs(self):
        self.assert_result(
            response(candidate([0], -1000), candidate([1], -1e308)),
            [["00", -1000.0], ["01", -1e308]],
        )

    def test_duplicate_sequences_rejected_regardless_of_metadata(self):
        first = candidate([0, 255], -3)
        first.update(token="a", id=1)
        last = candidate([0, 255], -4)
        last.update(token="b", id=2)
        self.assert_malformed(response(first, candidate([255, 0], -3), last))
        self.assert_malformed(response(first, deepcopy(first)))

    def test_distinct_sequences_with_shared_prefix_or_token(self):
        items = [candidate(octets, -2) for octets in ([0], [0, 0], [0, 1], [1, 0])]
        for item in items:
            item.update(token="same", id=42)
        self.assert_result(
            response(*items),
            [["00", -2.0], ["0000", -2.0], ["0001", -2.0], ["0100", -2.0]],
        )

    def test_mass_exactly_one(self):
        lp = math.log(0.5)
        self.assert_result(
            response(candidate([0], lp), candidate([1], lp)),
            [["00", lp], ["01", lp]],
        )

    def test_mass_tolerance_inclusive(self):
        for excess in (5e-11, 1e-10):
            with self.subTest(excess=excess):
                lp = math.log(excess)
                self.assertLessEqual(1.0 + math.exp(lp), 1.0 + 1e-10)
                self.assert_result(
                    response(candidate([0], 0), candidate([1], lp)),
                    [["00", 0.0], ["01", lp]],
                )

    def test_mass_above_tolerance(self):
        for excess in (1.001e-10, 2e-10, 0.01, 1.0):
            with self.subTest(excess=excess):
                lp = math.log(excess)
                self.assertGreater(1.0 + math.exp(lp), 1.0 + 1e-10)
                self.assert_malformed(response(candidate([0], 0), candidate([1], lp)))

    def test_mass_accumulated_across_all_candidates(self):
        self.assert_malformed(
            response(*(candidate([i], math.log(0.21)) for i in range(5)))
        )

    def test_malformed_messages_are_generic_and_consistent(self):
        marker = "SYNTHETIC_PRIVATE_MARKER"
        cases = [
            marker,
            {"error": {"message": marker}},
            {"choices": [{"finish_reason": marker}]},
            response({"token": marker, "logprob": -1}),
            response(candidate([marker])),
            response(candidate([65], marker)),
            response(candidate([65], 0), candidate([66], 0)),
            response(candidate([65], -2), candidate([65], -2)),
        ]
        messages = {self.assert_malformed(data) for data in cases}
        self.assertEqual(len(messages), 1)
