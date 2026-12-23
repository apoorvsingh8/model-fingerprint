import unittest
from email.message import Message
from unittest.mock import Mock, patch

from build import fetch_lineage as mod


COMMIT = "a" * 40
CONFIG = b'{"model_type":"gpt2"}'
LIMIT = 2 * 1024 * 1024


def response(status=200, body=CONFIG, commit=COMMIT, location=None,
             content_type="application/json", length=None):
    headers = Message()
    headers["Content-Type"] = content_type
    headers["Content-Length"] = str(len(body) if length is None else length)
    if commit is not None:
        headers["x-repo-commit"] = commit
    if location is not None:
        headers["Location"] = location
    result = Mock(status=status, headers=headers)
    result.getheader.side_effect = headers.get
    result.read.side_effect = lambda size: body[:size]
    return result


class DownloadTests(unittest.TestCase):
    def setUp(self):
        connection = patch.object(mod.http.client, "HTTPSConnection")
        sleep = patch.object(mod.time, "sleep")
        self.connect = connection.start()
        self.addCleanup(connection.stop)
        self.sleep = sleep.start()
        self.addCleanup(sleep.stop)
        self.conn = self.connect.return_value

    def download(self, *responses):
        self.conn.getresponse.side_effect = responses
        return mod.download("org/example", COMMIT, "config.json")

    def test_pinned_config(self):
        reply = response()
        self.assertEqual(self.download(reply), CONFIG)
        reply.read.assert_called_once_with(LIMIT + 1)
        method, path = self.conn.request.call_args.args[:2]
        self.assertEqual(method, "GET")
        self.assertEqual(path, f"/org/example/resolve/{COMMIT}/config.json")
        self.sleep.assert_not_called()

    def test_mismatched_commit(self):
        with self.assertRaises(mod.Failure):
            self.download(response(commit="b" * 40))

    def test_unsafe_redirects(self):
        for url in ("http://huggingface.co/config.json",
                    "https://example.org/config.json",
                    "https://huggingface.co.example.org/config.json",
                    "//example.org/config.json"):
            with self.subTest(url=url):
                self.connect.reset_mock()
                with self.assertRaises(mod.Failure):
                    self.download(response(302, location=url), response())
                self.connect.assert_called_once()
                self.conn.request.assert_called_once()

    def test_relative_redirect(self):
        path = f"/org/example/resolve/{COMMIT}/redirected/config.json"
        self.assertEqual(self.download(response(302, location=path), response()), CONFIG)
        self.assertEqual(self.conn.request.call_args.args[:2], ("GET", path))

    def test_retry_then_success(self):
        for status in (429, 503):
            with self.subTest(status=status):
                self.connect.reset_mock()
                self.sleep.reset_mock()
                replies = [response(status) for _ in range(3)]
                self.assertEqual(self.download(*replies, response()), CONFIG)
                self.assertEqual(self.conn.request.call_count, 4)
                delays = [call.args[0] for call in self.sleep.call_args_list]
                self.assertEqual(len(delays), 3)
                self.assertTrue(0 < delays[0] < delays[1] < delays[2])

    def test_retry_limit(self):
        for status in (429, 503):
            with self.subTest(status=status):
                self.connect.reset_mock()
                self.sleep.reset_mock()
                with self.assertRaises(mod.Failure):
                    self.download(*(response(status) for _ in range(5)))
                self.assertEqual(self.conn.request.call_count, 4)
                self.assertEqual(self.sleep.call_count, 3)

    def test_not_found(self):
        with self.assertRaises(mod.Failure):
            self.download(response(404))
        self.conn.request.assert_called_once()
        self.sleep.assert_not_called()

    def test_invalid_content(self):
        for name, reply in (
            ("malformed JSON", response(body=b'{"model_type":}')),
            ("HTML", response(body=b"<html></html>", content_type="text/html")),
            ("short body", response(length=len(CONFIG) + 1)),
            ("long body", response(length=len(CONFIG) - 1)),
        ):
            with self.subTest(case=name), self.assertRaises(mod.Failure):
                self.download(reply)

    def test_size_boundary(self):
        body = CONFIG.ljust(LIMIT)
        self.assertEqual(self.download(response(body=body)), body)
        with self.assertRaises(mod.Failure):
            self.download(response(body=body + b" "))

    def test_oversize_without_length(self):
        reply = response(body=CONFIG.ljust(LIMIT + 1))
        del reply.headers["Content-Length"]
        with self.assertRaises(mod.Failure):
            self.download(reply)
        reply.read.assert_called_once_with(LIMIT + 1)


if __name__ == "__main__":
    unittest.main()
