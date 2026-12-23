import io
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from identify import run


BASE = "https://api.example.com/v1"
LIMIT = 1 << 20


def usage(count):
    return json.dumps({"usage": {"prompt_tokens": count}}).encode()


class Response:
    def __init__(self, status=200, body=None, headers=None):
        self.status = status
        self.body = io.BytesIO(usage(7) if body is None else body)
        self.headers = {k.lower(): v for k, v in (headers or {}).items()}
        self.closed = False

    def read(self, size):
        return self.body.read(size)

    def getheader(self, name, default=None):
        return self.headers.get(name.lower(), default)

    def close(self):
        self.closed = True


class EndpointTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {
            "OPENAI_BASE_URL": BASE,
            "OPENAI_MODEL": "test-model",
        }, clear=True))
        self.https = self.enterContext(patch("http.client.HTTPSConnection"))
        self.http = self.enterContext(patch("http.client.HTTPConnection"))
        self.sleep = self.enterContext(patch("time.sleep"))
        self.connection = self.https.return_value

    def count(self, *responses):
        self.connection.getresponse.side_effect = responses
        return run.Endpoint().prompt_count("hello")

    def reject(self, *responses):
        with self.assertRaises(Exception) as caught:
            self.count(*responses)
        self.assertNotIsInstance(caught.exception, (StopIteration, AssertionError))

    def test_request(self):
        os.environ["OPENAI_API_KEY"] = "test-placeholder"
        self.assertEqual(self.count(Response()), 7)
        self.https.assert_called_once()
        self.connection.request.assert_called_once()
        args, kwargs = self.connection.request.call_args
        self.assertEqual(args[:2], ("POST", "/v1/chat/completions"))
        body = args[2] if len(args) > 2 else kwargs["body"]
        headers = args[3] if len(args) > 3 else kwargs["headers"]
        headers = {k.lower(): v for k, v in headers.items()}
        self.assertEqual(headers["authorization"], "Bearer test-placeholder")
        payload = json.loads(body)
        self.assertEqual(payload["model"], "test-model")
        self.assertEqual(payload["messages"], [{"role": "user", "content": "hello"}])
        self.assertEqual(payload["max_tokens"], 1)
        self.assertEqual(payload["temperature"], 0)
        self.assertIs(payload.get("stream", False), False)
        self.connection.close.assert_called()

    def test_without_key(self):
        self.assertEqual(self.count(Response()), 7)
        args, kwargs = self.connection.request.call_args
        headers = args[3] if len(args) > 3 else kwargs.get("headers", {})
        self.assertNotIn("authorization", {k.lower() for k in headers})

    def test_redirects(self):
        for status in (301, 302, 303, 307, 308):
            with self.subTest(status=status):
                self.https.reset_mock()
                self.reject(Response(status, headers={
                    "Location": "https://other.example.com/v1/chat/completions"
                }), Response())
                self.https.assert_called_once()
                self.connection.request.assert_called_once()
                self.http.assert_not_called()

    def test_retry_limit(self):
        for status in (429, 503):
            for succeeds in (True, False):
                with self.subTest(status=status, succeeds=succeeds):
                    self.https.reset_mock()
                    self.sleep.reset_mock()
                    responses = [Response(status), Response(status),
                                 Response(200 if succeeds else status)]
                    if succeeds:
                        self.assertEqual(self.count(*responses), 7)
                    else:
                        self.reject(*responses, Response())
                    self.assertEqual(self.connection.request.call_count, 3)
                    self.assertEqual(self.connection.getresponse.call_count, 3)
                    self.assertEqual(self.sleep.call_count, 2)

    def test_nonretryable_error(self):
        self.reject(Response(400), Response())
        self.connection.request.assert_called_once()
        self.sleep.assert_not_called()

    def test_invalid_json(self):
        for body in (
            b"",
            b'{"usage":',
            b'{"usage":{"prompt_tokens":1,"prompt_tokens":2}}',
            b'{"usage":{"prompt_tokens":1},"usage":{"prompt_tokens":2}}',
            b'{"usage":{}}',
            b'{}',
            b'{"usage":{"prompt_tokens":7}} trailing',
        ):
            with self.subTest(body=body):
                self.reject(Response(body=body))

    def test_invalid_counts(self):
        for count in (True, False, -1, 1_000_000_001, 1.5, "7", None):
            with self.subTest(count=count):
                self.reject(Response(body=usage(count)))

    def test_count_boundaries(self):
        for count in (0, 1_000_000_000):
            with self.subTest(count=count):
                result = self.count(Response(body=usage(count)))
                self.assertIs(type(result), int)
                self.assertEqual(result, count)

    def test_body_size_boundary(self):
        body = usage(7).ljust(LIMIT, b" ")
        self.assertEqual(self.count(Response(body=body)), 7)
        self.reject(Response(body=body + b" "))

    def test_invalid_base_urls(self):
        for url in (
            "https://user@api.example.com/v1",
            "https://user:pass@api.example.com/v1",
            BASE + "?query=value",
            BASE + "#fragment",
            "http://api.example.com/v1",
            "https://api.example.com:abc/v1",
            "https://api.example.com:-1/v1",
            "https://api.example.com:0/v1",
            "https://api.example.com:65536/v1",
        ):
            with self.subTest(url=url):
                os.environ["OPENAI_BASE_URL"] = url
                self.reject(Response())
                self.https.assert_not_called()
                self.http.assert_not_called()


if __name__ == "__main__":
    unittest.main()
