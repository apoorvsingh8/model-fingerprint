import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import call, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from identify import run


class IdentifyTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.paths = [self.root / name for name in ("target.json", "a.json", "b.json")]
        endpoint = patch.object(run, "Endpoint")
        self.endpoint = endpoint.start()
        self.addCleanup(endpoint.stop)
        self.endpoint.side_effect = AssertionError("Unexpected endpoint construction")

    def invoke(self, args, expected=0):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            status = run.main(list(args))
        self.assertIs(type(status), int)
        self.assertEqual(status, expected)
        if expected == 1:
            self.assertEqual(stdout.getvalue(), "")
            self.assertEqual(stderr.getvalue().rstrip("\n"), "identify failed")
        else:
            self.assertEqual(stderr.getvalue(), "")
        return stdout.getvalue()

    def offline(self, args, expected=0):
        try:
            return self.invoke(args, expected)
        finally:
            self.endpoint.assert_not_called()

    @staticmethod
    def profile(logprob=-0.5, bit=0):
        return {
            "schema": "identify.signals.v1",
            "p": [[["2041", logprob]] for _ in range(64)],
            "b": [bit] * 12,
            "requests": 76,
            "length_stops": 0,
        }

    def write_profiles(self, *profiles):
        for path, profile in zip(self.paths, profiles):
            path.write_text(json.dumps(profile), encoding="utf-8")

    def match_args(self):
        return ["match", *map(str, self.paths), "--compatible"]

    @staticmethod
    def responses():
        prefix = [
            {
                "model": "private-model-marker",
                "headers": {"x-test": "private-header-marker"},
                "choices": [{
                    "finish_reason": "length",
                    "logprobs": {
                        "content": [{
                            "top_logprobs": [{"bytes": [32, 65], "logprob": -0.5}]
                        }]
                    },
                }],
            }
            for _ in range(64)
        ]
        behavior = [
            {
                "model": "private-model-marker",
                "headers": {"x-test": "private-header-marker"},
                "choices": [{
                    "finish_reason": "stop",
                    "message": {
                        "role": "assistant",
                        "content": f"private-response-marker-{index}",
                    },
                }],
            }
            for index in range(12)
        ]
        return prefix + behavior

    def enable_endpoint(self, responses):
        self.endpoint.side_effect = None
        chat = self.endpoint.return_value.chat
        chat.side_effect = responses
        return chat

    def test_signals_collects_compact_profile(self):
        chat = self.enable_endpoint(self.responses())
        output = self.invoke(["signals"])
        self.assertEqual(chat.call_count, 76)
        for invocation in chat.call_args_list:
            self.assertEqual(len(invocation.args), 1)
            self.assertIsInstance(invocation.args[0], dict)
            self.assertEqual(invocation, call(invocation.args[0]))
        for marker in ("private-model-marker", "private-header-marker", "private-response-marker"):
            self.assertNotIn(marker, output)
        profile = json.loads(output)
        self.assertEqual(output.splitlines(), [json.dumps(profile, separators=(",", ":"))])
        self.assertEqual(set(profile), {"schema", "p", "b", "requests", "length_stops"})
        self.assertEqual(profile["schema"], "identify.signals.v1")
        self.assertEqual(profile["p"], self.profile()["p"])
        self.assertIsInstance(profile["b"], list)
        self.assertEqual(len(profile["b"]), 12)
        for bit in profile["b"]:
            self.assertIs(type(bit), int)
            self.assertIn(bit, (0, 1))
        self.assertIs(type(profile["requests"]), int)
        self.assertEqual(profile["requests"], 76)
        self.assertIs(type(profile["length_stops"]), int)
        self.assertEqual(profile["length_stops"], 0)

    def test_signals_endpoint_failure_is_redacted(self):
        responses = self.responses()
        responses[-1] = RuntimeError("private-response-marker private-header-marker")
        self.enable_endpoint(responses)
        self.invoke(["signals"], 1)

    def test_signals_rejects_malformed_responses_at_phase_boundaries(self):
        for index in (0, 63, 64, 75):
            with self.subTest(index=index):
                responses = self.responses()
                responses[index] = {"choices": [], "model": "private-model-marker"}
                self.enable_endpoint(responses)
                self.invoke(["signals"], 1)

    def comparison(self):
        result = json.loads(self.offline(self.match_args()))
        self.assertEqual(
            set(result),
            {"schema", "nearest", "votes", "used", "probability", "behavior", "combined"},
        )
        self.assertEqual(result["schema"], "identify.signal-comparison.v1")
        self.assertIn(result["nearest"], ("A", "B", None))
        for key in ("votes", "used"):
            self.assertIs(type(result[key]), int)
        for key in ("probability", "behavior", "combined"):
            distances = result[key]
            if distances is not None:
                self.assertIsInstance(distances, list)
                self.assertEqual(len(distances), 2)
                for distance in distances:
                    self.assertIn(type(distance), (int, float))
                    self.assertGreaterEqual(distance, 0)
                    self.assertLess(distance, float("inf"))
        return result

    def test_match_requires_compatible_flag(self):
        self.write_profiles(self.profile(), self.profile(), self.profile())
        self.offline(self.match_args()[:-1], 1)

    def test_match_identical_profiles_abstains(self):
        self.write_profiles(self.profile(), self.profile(), self.profile())
        result = self.comparison()
        self.assertIsNone(result["nearest"])
        for key in ("probability", "behavior", "combined"):
            if result[key] is not None:
                self.assertEqual(result[key], [0, 0])

    def test_below_one_percent_shared_mass_abstains(self):
        self.write_profiles(self.profile(), self.profile(), self.profile(-5.0, 1))
        result = self.comparison()
        self.assertIsNone(result["nearest"])
        self.assertEqual(result["used"], 0)

    def test_match_favors_exact_candidate_in_either_position(self):
        for label, index in (("A", 0), ("B", 1)):
            with self.subTest(label=label):
                candidates = [self.profile(-4.0, 1), self.profile(-4.0, 1)]
                candidates[index] = self.profile()
                self.write_profiles(self.profile(), *candidates)
                result = self.comparison()
                self.assertEqual(result["nearest"], label)
                for key in ("probability", "behavior", "combined"):
                    distances = result[key]
                    self.assertIsNotNone(distances)
                    self.assertEqual(distances[index], 0)
                    self.assertGreater(distances[1 - index], 0)

    def test_match_rejects_missing_or_unparseable_file_in_each_position(self):
        for index, path in enumerate(self.paths):
            for contents in (None, "", '{"private-file-marker":', "null", "[]"):
                with self.subTest(index=index, contents=contents):
                    self.write_profiles(self.profile(), self.profile(), self.profile())
                    if contents is None:
                        path.unlink()
                    else:
                        path.write_text(contents, encoding="utf-8")
                    self.offline(self.match_args(), 1)

    def test_match_rejects_invalid_profile_shapes_and_values(self):
        cases = [
            ("schema", "private-schema-marker"),
            ("p", self.profile()["p"][:-1]),
            ("p", self.profile()["p"] + [[["2041", -0.5]]]),
            ("b", [0] * 11),
            ("b", [0] * 13),
            ("b", [0] * 11 + [2]),
            ("b", [-1] + [0] * 11),
            ("b", [True] + [0] * 11),
            ("requests", 75),
            ("length_stops", -1),
        ]
        for index, (key, value) in enumerate(cases):
            with self.subTest(case=index, key=key):
                malformed = self.profile()
                malformed[key] = value
                self.write_profiles(malformed, self.profile(), self.profile())
                self.offline(self.match_args(), 1)

    def test_match_rejects_malformed_probability_pairs(self):
        for pair in (
            ["2041"],
            ["2041", -0.5, "private-file-marker"],
            ["2g", -0.5],
            ["abc", -0.5],
            ["AF", -0.5],
            ["2041", "private-file-marker"],
            ["2041", None],
        ):
            with self.subTest(pair=pair):
                malformed = self.profile()
                malformed["p"][-1] = [pair]
                self.write_profiles(self.profile(), self.profile(), malformed)
                self.offline(self.match_args(), 1)

    def test_help_is_offline(self):
        for args, terms in (
            (["--help"], ("signals", "match")),
            (["signals", "--help"], ("signals",)),
            (["match", "--help"], ("match", "--compatible")),
        ):
            with self.subTest(args=args):
                output = self.offline(args).lower()
                for term in terms:
                    self.assertIn(term, output)


if __name__ == "__main__":
    unittest.main()
