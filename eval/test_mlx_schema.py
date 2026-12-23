import json
import unittest
from mlx_schema import validate

MODES = ("strict", "count-v1")
MAX = 2**53 - 1
CANARY = "synthetic sample text"


def encode(obj):
    return json.dumps(obj, separators=(",", ":")).encode()


def envelope():
    return dict(id="x", system_fingerprint="fp", model="default_model",
                object="chat.completion", created=0,
                choices=[dict(index=0, finish_reason="stop",
                              message=dict(role="assistant", content=CANARY))],
                usage=dict(prompt_tokens=2, completion_tokens=1, total_tokens=3))


class TestSchema(unittest.TestCase):
    def bad(self, body, modes=MODES):
        for mode in modes:
            with self.subTest(mode=mode):
                with self.assertRaises(ValueError) as caught:
                    validate(body, mode=mode)
                e = caught.exception
                self.assertIs(type(e), ValueError)
                self.assertIsNone(e.__context__)
                self.assertIsNone(e.__cause__)
                self.assertNotIn(CANARY, repr(e.args))
                self.assertNotIn(CANARY, repr(vars(e)))
                self.assertNotIn(CANARY, str(e))

    def good(self, obj, count, kind):
        for mode in MODES:
            if kind == "null" and mode == "strict":
                self.bad(encode(obj), (mode,))
                continue
            result = validate(encode(obj), mode=mode)
            self.assertIs(type(result), tuple)
            self.assertEqual(result, (count, kind))
            self.assertIs(type(result[0]), int)
            self.assertIs(type(result[1]), str)

    def test_content(self):
        o = envelope()
        self.assertEqual(validate(encode(o)), (2, "text"))
        for value, kind in [(CANARY, "text"), (" \n😀", "text"),
                            ("", "empty"), (None, "null")]:
            o["choices"][0]["message"]["content"] = value
            self.good(o, 2, kind)
        with self.assertRaises(ValueError):
            validate(encode(o))
        self.bad(encode(envelope()), ("", "count", None, True, CANARY))

    def test_keys(self):
        o = envelope()
        c = o["choices"][0]
        u = o["usage"]
        d = u["prompt_tokens_details"] = {"cached_tokens": 2}
        self.good(o, 2, "text")
        for node in (o, c, c["message"], u, d):
            for key in list(node):
                if key != "prompt_tokens_details":
                    value = node.pop(key)
                    self.bad(encode(o))
                    node[key] = value
            for key in ("error", "tools", "tool_calls", "function_call",
                        "refusal", "reasoning", "reasoning_content",
                        "logprobs", "delta", "stream", CANARY):
                node[key] = None
                self.bad(encode(o))
                del node[key]

    def test_values(self):
        o = envelope()
        c = o["choices"][0]
        u = o["usage"]
        d = u["prompt_tokens_details"] = {"cached_tokens": 0}
        ints = [False, True, -1, 0.0, "0", MAX + 1, None]
        for node, key, values in [
            (o, "id", ["", " \t", 1]), (o, "system_fingerprint", ["", "\u2003", None]),
            (o, "model", ["other"]), (o, "object", ["chat.completion.chunk"]),
            (o, "created", ints), (o, "choices", [[], [c, c], {}, [None]]),
            (c, "index", ints + [1]), (c, "finish_reason", ["tool_calls", None]),
            (c, "message", [None, []]), (c["message"], "role", ["user"]),
            (c["message"], "content", [False, 0, [], {}]),
            (o, "usage", [None, []]), (u, "prompt_tokens", ints),
            (u, "completion_tokens", ints + [2]), (u, "total_tokens", ints + [2]),
            (u, "prompt_tokens_details", [None, []]),
            (d, "cached_tokens", ints + [3])]:
            old = node[key]
            for value in values:
                node[key] = value
                self.bad(encode(o))
            node[key] = old

    def test_limits(self):
        o = envelope()
        o["created"] = MAX
        o["choices"][0]["finish_reason"] = "length"
        for n in (0, MAX):
            o["usage"].update(prompt_tokens=n, completion_tokens=0, total_tokens=n,
                              prompt_tokens_details={"cached_tokens": n})
            self.good(o, n, "text")
        b = encode(o).ljust(1048576)
        for mode in MODES:
            self.assertEqual(validate(b, mode=mode), (MAX, "text"))
        self.bad(b + b" ")

    def test_wire(self):
        b = encode(envelope())
        for v in (b"", b"0", b"[]", b+b, b[:-1], b"\xef\xbb\xbf"+b,
                  b.decode(), bytearray(b), b.decode().encode("utf-16"),
                  b.replace(b'"id"', b'"\\u0069d":"x","id"'),
                  b.replace(b'"role"', b'"role":"assistant","role"')):
            self.bad(v)
        for v in (b'"\xff"', b'"\\ud800"', b'"\\udfff"', b'"\x00"',
                  b'NaN', b'Infinity', b'-Infinity', b'1e999'):
            self.bad(b.replace(encode(CANARY), v))
