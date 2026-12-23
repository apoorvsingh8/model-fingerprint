import importlib.util
import ipaddress
import json
import os
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("template_probe", "site/template_probe.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class ProbeFailures(unittest.TestCase):
    def setUp(self):
        env = dict(BASE_URL="https://example.org/v1", MODEL="m", API_KEY="key")
        for mock in (patch.dict(os.environ, env, clear=True),
                     patch("sys.argv", ["probe"]), patch("time.sleep"),
                     patch("http.client.HTTPConnection"),
                     patch("http.client.HTTPSConnection")):
            self.addCleanup(mock.stop)
            self.factory = mock.start()
        self.conn = self.factory.return_value
        self.response = self.conn.getresponse.return_value.__enter__.return_value
        self.response.status = 200
        self.response.length = None

    def test_endpoint(self):
        loopback = f"[{ipaddress.IPv6Address(1)}]"
        for url in ("http://example.org", "http://localhost", "http://127.1",
                    "http://" + str(ipaddress.IPv4Address(0xC0000201)), f"http://[{ipaddress.IPv6Address(2)}]", "ftp://localhost",
                    "https://user@host", "https://host:0", "https://host:65536",
                    "https://host?", "https://host#", "https://host\\evil",
                    "https://host\n", "https://%68ost", f"https://{loopback}evil"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                os.environ["BASE_URL"] = url + "/v1"
                probe.endpoint()
        for host in (str(ipaddress.IPv4Address(0x7f000001)), loopback):
            os.environ["BASE_URL"] = "http://" + host + "/v1"
            self.assertIs(probe.endpoint()[0], probe.http.client.HTTPConnection)

    def test_input(self):
        for field, value in (("MODEL", " \t"), ("API_KEY", "x\r\nX: y"),
                             ("API_KEY", "a b"), ("API_KEY", "雪")):
            with patch.dict(os.environ, {field: value}), self.assertRaises(ValueError):
                probe.main()
        with patch("sys.argv", ["probe", "--unknown"]), self.assertRaises(ValueError):
            probe.main()
        self.factory.assert_not_called()

    def measure(self, raw):
        self.response.read.return_value = raw
        return probe.measure(probe.endpoint(), "m", "key", probe.fixture("user"))

    def test_counts(self):
        for count in (False, True, -1, 10**9 + 1, 1.0, "1", None, [], {}):
            with self.subTest(count=count), self.assertRaises(ValueError):
                self.measure(json.dumps({"usage": {"prompt_tokens": count}}).encode())
        for count in (0, 10**9):
            raw = json.dumps({"usage": {"prompt_tokens": count}}).encode()
            self.assertEqual(self.measure(raw), count)

    def test_bad_json(self):
        for raw in (b'[]', b'{"usage":[]}', b'{"usage":{}}',
                    b'{"usage":{"prompt_tokens":1,"prompt_tokens":2}}',
                    b'{"usage":{},"usage":{"prompt_tokens":1}}',
                    b'{"error":null,"usage":{"prompt_tokens":1}}'):
            with self.subTest(raw=raw), self.assertRaises((ValueError, KeyError)):
                self.measure(raw)

    def test_cap(self):
        raw = b'{"usage":{"prompt_tokens":1}}'.ljust(probe.LIMIT)
        self.assertEqual(self.measure(raw), 1)
        with self.assertRaises(ValueError):
            self.measure(raw + b" ")
        self.response.read.assert_called_with(probe.LIMIT + 1)
        self.response.read.reset_mock()
        self.response.length = probe.LIMIT + 1
        with self.assertRaises(ValueError):
            self.measure(raw)
        self.response.read.assert_not_called()

    def test_http_error_no_retry(self):
        self.response.status = 503
        with self.assertRaises(ValueError):
            probe.main()
        self.factory.assert_called_once()
        self.conn.request.assert_called_once()
        self.conn.close.assert_called_once()
        self.response.read.assert_not_called()

    def test_cancel(self):
        del os.environ["API_KEY"]
        with patch("getpass.getpass", side_effect=KeyboardInterrupt) as prompt:
            with self.assertRaises(KeyboardInterrupt):
                probe.main()
            prompt.assert_called_once()
        self.factory.assert_not_called()


if __name__ == "__main__":
    unittest.main()
