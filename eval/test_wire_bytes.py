import json
import unittest

from probability_wire import parse_top


def response(logprobs, finish="stop", text=""):
    choice = {"text": text, "finish_reason": finish, "logprobs": logprobs}
    return json.dumps({"choices": [choice]}, ensure_ascii=False).encode("utf-8")


def available(rows, **kwargs):
    top = [{"id": i, "token": token, "logprob": lp} for i, token, lp in rows]
    row = {"id": 999, "token": "ignored", "logprob": -99, "top_logprobs": top}
    return response({"content": [row]}, **kwargs)


class ParseTopTests(unittest.TestCase):
    def test_all_bytes(self):
        direct = set(range(33, 127)) | set(range(161, 173)) | set(range(174, 256))
        extra = iter(range(256, 324))
        alphabet = [chr(b if b in direct else next(extra)) for b in range(256)]
        for b, symbol in enumerate(alphabet):
            with self.subTest(byte=b):
                body = available([(0, symbol, 0)])
                result = parse_top(body, {0: symbol}, k=1)
                self.assertEqual(len(result), 1)
                self.assertEqual(result[0][0], bytes([b]))
                self.assertIsInstance(result[0][1], float)

    def test_received_order_and_partial_utf8(self):
        rows = [(8, "Ġhello", -4.5), (0, "Ã", -1.5), (7, "©", -3.0),
                (2, "Ċ", -2.0), (4, "Ã©", -5.0)]
        vocab = {i: token for i, token, _ in rows}
        result = parse_top(available(rows, finish="length", text="�"), vocab)
        self.assertEqual([b for b, _ in result],
                         [b" hello", b"\xc3", b"\xa9", b"\n", b"\xc3\xa9"])
        self.assertEqual(sorted(range(5), key=lambda i: result[i][1]),
                         [4, 0, 2, 3, 1])

    def test_maximum_count_and_token_length(self):
        vocab = {i: chr(65 + i) * 4096 for i in range(10)}
        rows = [(i, token, -4) for i, token in vocab.items()]
        result = parse_top(available(rows), vocab, k=10)
        self.assertEqual([b for b, _ in result],
                         [token.encode("ascii") for token in vocab.values()])

    def test_unavailable(self):
        self.assertIsNone(parse_top(response(None), {}))
        body = b'{"choices":[{"text":"x","finish_reason":"length"}]}'
        self.assertIsNone(parse_top(body, {}))


if __name__ == "__main__":
    unittest.main()
