import json
import unittest

from probability_wire import parse_top


class InvalidEvidence(unittest.TestCase):
    def setUp(self):
        self.vocab = {0: "a", 1: "b", 2: "a", 3: "", 4: "☃", 5: "x" * 4097}
        self.rows = [{"id": i, "token": t, "logprob": -1.0} for i, t in enumerate("ab")]
        self.row = {"top_logprobs": self.rows}
        self.choice = {"finish_reason": "stop", "text": "private_marker",
                       "logprobs": {"content": [self.row]}}
        self.body = {"choices": [self.choice]}

    def reject(self, body=None, k=2):
        if body is None:
            body = self.body
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        with self.assertRaises(ValueError) as caught:
            parse_top(body, self.vocab, k=k)
        self.assertNotIn("private_marker", str(caught.exception))

    def test_wire(self):
        raw = json.dumps(self.body).encode()
        for body in (b"", b"\xff", b"{", b"null", b"[]", raw + b"{}",
                     raw.ljust(1048577), raw.replace(b"private_marker", b"\xff")):
            self.reject(body)

    def test_duplicate_keys(self):
        raw = json.dumps(self.body).encode()
        for key in ("choices", "text", "logprobs", "content", "top_logprobs", "id"):
            field = json.dumps(key).encode() + b":"
            self.reject(raw.replace(field, field + b"null," + field, 1))
        self.reject(raw.replace(b'"id":', b'"\\u0069d":0,"id":', 1))

    def test_envelope(self):
        for value in (None, False, {}, "private_marker"):
            self.reject(dict(self.body, error=value))
        for choices in (None, {}, [], [None], [self.choice] * 2):
            self.reject({"choices": choices})
        for key, values in (("finish_reason", [None, "eos", 1]), ("text", [None, 1])):
            self.reject({"choices": [{k: v for k, v in self.choice.items() if k != key}]})
            for value in values:
                self.reject({"choices": [dict(self.choice, **{key: value})]})

    def test_structure(self):
        for lp in (False, [], {}, {"content": None}, {"content": {}},
                   {"content": []}, {"content": [self.row] * 2}, {"content": [None]},
                   {"content": [{}]}, {"content": [{"top_logprobs": {}}]}):
            self.reject({"choices": [dict(self.choice, logprobs=lp)]})

    def test_lengths(self):
        for k in (True, False, 0, -1, 11, 2.0, "2", None, 1, 3):
            self.reject(k=k)
        for rows in (None, [], self.rows[:1], self.rows * 2, [None, self.rows[1]]):
            self.row["top_logprobs"] = rows
            self.reject()

    def test_alternatives(self):
        original = self.rows[0]
        for key, values in (("id", [True, -1, 0.0, "0", None, 99, 1]),
                            ("token", ["b", "", None, 1, "private_marker"]),
                            ("logprob", [True, None, "0", 0.01, float("nan"),
                                         float("inf"), float("-inf")])):
            self.rows[0] = {k: v for k, v in original.items() if k != key}
            self.reject()
            for value in values:
                self.rows[0] = dict(original, **{key: value})
                self.reject()
        for i in (0, 2, 3, 4, 5):
            self.rows[0] = original
            self.rows[1] = dict(original, id=i, token=self.vocab[i])
            self.reject()

    def test_scoring(self):
        self.rows[0]["logprob"] = 0
        self.reject()
        self.rows[1]["logprob"] = -13.8
        self.reject()
        self.reject(json.dumps(self.body).encode().replace(b"-13.8", b"-1e999"))
