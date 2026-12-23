import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from identify.signals import collect


RAW = "private assistant response"


def response():
    tokens = [
        {"token": c, "bytes": [ord(c)], "logprob": -1.7}
        for c in "abcde"
    ]
    return {
        "model": "private-model",
        "choices": [{
            "index": 0,
            "finish_reason": "stop",
            "message": {"role": "assistant", "content": "a"},
            "logprobs": {"content": [{**tokens[0], "top_logprobs": tokens}]},
        }],
    }


class Endpoint:
    def __init__(self, at=None, change=None):
        self.calls = []
        self.at = at
        self.change = change

    def chat(self, fields):
        self.calls.append(fields)
        reply = response()
        if len(self.calls) > 64:
            choice = reply["choices"][0]
            del choice["logprobs"]
            choice["message"]["content"] = RAW
        if len(self.calls) == self.at:
            self.change(reply)
        return reply


class CollectTests(unittest.TestCase):
    def setUp(self):
        self.prefixes = [f"prefix {i}" for i in range(64)]
        self.items = [{"id": str(i), "prompt": f"prompt {i}"} for i in range(12)]
        self.scorer = Mock(return_value=2)

    def run_collect(self, endpoint):
        return collect(endpoint, self.prefixes, self.items, self.scorer)

    def rejected(self, at, change):
        endpoint = Endpoint(at, change)
        with self.assertRaises(ValueError) as caught:
            self.run_collect(endpoint)
        error = caught.exception
        self.assertEqual(len(endpoint.calls), at)
        self.assertEqual(self.scorer.call_count, max(0, at - 65))
        self.assertNotIn(RAW, repr(error))
        self.assertNotIn("private-model", repr(error))
        self.assertIsNone(error.__cause__)
        self.assertTrue(error.__context__ is None or error.__suppress_context__)

    def test_endpoint_failures(self):
        def fail(reply):
            raise RuntimeError(RAW)

        for at in (1, 64, 65, 76):
            with self.subTest(at=at):
                self.scorer.reset_mock()
                self.rejected(at, fail)

    def test_missing_bytes(self):
        def change(reply):
            token = reply["choices"][0]["logprobs"]["content"][0]
            del token["top_logprobs"][2]["bytes"]

        self.rejected(1, change)

    def test_unsupported_logprobs(self):
        self.rejected(64, lambda r: r["choices"][0].update(logprobs=None))

    def test_assistant_tools(self):
        self.rejected(65, lambda r: r["choices"][0]["message"].update(
            tool_calls=[{"type": "function", "id": "call"}]))

    def test_invalid_replies(self):
        for change in (
            lambda r: r.update(choices=[]),
            lambda r: r["choices"].append(r["choices"][0]),
            lambda r: r.update(choices=[None]),
            lambda r: r.update(error=RAW),
            lambda r: r.update(errors=[RAW]),
            lambda r: r["choices"][0].update(error=RAW),
            lambda r: r["choices"][0].update(errors=[RAW]),
            lambda r: r["choices"][0].update(finish_reason="content_filter"),
            lambda r: r["choices"][0]["message"].update(role="user"),
            lambda r: r["choices"][0]["message"].update(content=None),
        ):
            with self.subTest(change=change):
                self.rejected(65, change)

    def test_scorer_failure(self):
        self.scorer.side_effect = RuntimeError(RAW)
        endpoint = Endpoint()
        with self.assertRaises(ValueError) as caught:
            self.run_collect(endpoint)
        self.assertEqual(len(endpoint.calls), 65)
        error = caught.exception
        self.assertNotIn(RAW, repr(error))
        self.assertIsNone(error.__cause__)
        self.assertTrue(error.__context__ is None or error.__suppress_context__)

    def test_invalid_arguments_make_no_calls(self):
        p, items, score = self.prefixes, self.items, self.scorer
        cases = [
            (tuple(p), items, score),
            (p[:-1], items, score),
            (p + ["extra"], items, score),
            (p[:-1] + [p[0]], items, score),
            (p, tuple(items), score),
            (p, items[:-1], score),
            (p, items + [{"id": "extra", "prompt": "x"}], score),
            (p, items[:-1] + [items[0]], score),
            (p, items, None),
        ]
        for value in ("", "x" * 501, None, 1):
            cases.append((p[:-1] + [value], items, score))
            cases.append((p, items[:-1] + [{"id": "last", "prompt": value}], score))
        for item in (None, {}, {"prompt": "x"}, {"id": "last"}):
            cases.append((p, items[:-1] + [item], score))
        for i, args in enumerate(cases):
            with self.subTest(case=i):
                endpoint = Endpoint()
                with self.assertRaises(ValueError):
                    collect(endpoint, *args)
                self.assertEqual(endpoint.calls, [])
                score.assert_not_called()

    def test_requests_and_result(self):
        self.prefixes[-1] = "x" * 500
        self.items[-1]["prompt"] = "y" * 500
        endpoint = Endpoint(65, lambda r: r["choices"][0].update(finish_reason="length"))
        result = self.run_collect(endpoint)
        self.assertEqual(set(result), {"schema", "p", "b", "requests", "length_stops"})
        self.assertEqual(result["schema"], "identify.signals.v1")
        self.assertEqual(result["requests"], 76)
        self.assertEqual(result["length_stops"], 1)
        self.assertIsInstance(result["p"], list)
        self.assertEqual(len(result["p"]), 64)
        self.assertEqual(result["b"], [0] + [1] * 11)
        self.assertTrue(all(type(x) is int for x in result["b"]))
        self.assertNotIn(RAW, repr(result))
        self.assertNotIn("private-model", repr(result))
        self.assertEqual([c.args for c in self.scorer.call_args_list],
                         [(item, RAW) for item in self.items[1:]])
        prompts = self.prefixes + [item["prompt"] for item in self.items]
        self.assertEqual(len(endpoint.calls), 76)
        for i, prompt in enumerate(prompts):
            expected = {
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0,
                "stream": False,
                "max_tokens": 1 if i < 64 else 64,
            }
            if i < 64:
                expected.update(logprobs=True, top_logprobs=5)
            self.assertEqual(endpoint.calls[i], expected)

    def test_empty_stop_is_not_scored(self):
        endpoint = Endpoint(76, lambda r: r["choices"][0]["message"].update(content=""))
        result = self.run_collect(endpoint)
        self.assertEqual(result["b"], [1] * 11 + [0])
        self.assertEqual(result["length_stops"], 0)
        self.assertEqual(self.scorer.call_count, 11)


if __name__ == "__main__":
    unittest.main()
