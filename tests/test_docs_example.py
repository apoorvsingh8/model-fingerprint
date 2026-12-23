"""Synthetic replay for [Getting started](../docs/getting-started.md).

Uses [the published reference](../data/reference.json) and the real
[CLI client](../src/identify/run.py). No live inference or accuracy estimate.
"""

import io
import ipaddress
import json
import os
import socket
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "src"), *sys.path]):
    from identify import run


COUNTS = (20, 26, 30, 30, 33, 27, 27, 28, 27, 27, 23, 23, 24)
EXAMPLE = (
    '{"version":1,"reference":"4aeade0033","set":4,'
    '"counts":[20,26,30,30,33,27,27,28,27,27,23,23,24]}'
)
WINNER = "Meta Muse Glimmer / Spark · Llama 4"
BROWSER_LINE = "IDENTIFY v1 set=4aeade0033-4 base=20 " + " ".join(
    f"p{i:02d}={n}" for i, n in enumerate(COUNTS[1:], 1)
)
MODEL = "synthetic-replay"


class DocsExampleTests(unittest.TestCase):
    def setUp(self):
        reference_path = ROOT / "data" / "reference.json"
        self.reference = json.loads(reference_path.read_text(encoding="utf-8"))
        self.assertEqual(self.reference["version"], "4aeade0033")
        self.enterContext(patch.object(run, "reference", return_value=self.reference))
        self.enterContext(patch("identify.reports.reference", return_value=self.reference))
        self.enterContext(patch.object(run, "MIN_INTERVAL", 0.0))
        self.enterContext(patch.dict(os.environ, {}, clear=True))

    def start_server(self, counts):
        host = socket.gethostbyname("localhost")
        self.assertTrue(ipaddress.ip_address(host).is_loopback)
        requests = []
        self.requests = requests

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                index = len(requests)
                requests.append(
                    (
                        self.command,
                        self.path,
                        self.headers.get("Content-Type"),
                        self.headers.get("Authorization"),
                        body,
                    )
                )
                if index >= len(counts):
                    self.send_error(400)
                    return
                payload = json.dumps(
                    {"usage": {"prompt_tokens": counts[index]}}
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        server = ThreadingHTTPServer((host, 0), Handler)
        self.addCleanup(server.server_close)
        thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        os.environ.update(
            OPENAI_BASE_URL=f"http://{host}:{server.server_port}/v1",
            OPENAI_MODEL=MODEL,
        )

    def invoke(self, *args):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            status = run.main(list(args))
        return status, stdout.getvalue(), stderr.getvalue()

    def assert_requests(self, count):
        ref = self.reference
        probes = [""] + [ref["probes"][i] for i in ref["sets"][4]]
        self.assertEqual(len(probes), 13)
        self.assertEqual(len(self.requests), count)
        for index, request in enumerate(self.requests):
            with self.subTest(request=index):
                method, path, content_type, authorization, body = request
                self.assertEqual(method, "POST")
                self.assertEqual(path, "/v1/chat/completions")
                self.assertEqual(content_type, "application/json")
                self.assertIsNone(authorization)
                expected = {
                    "messages": [
                        {
                            "role": "user",
                            "content": ref["prefix"] + probes[index] + ref["suffix"],
                        }
                    ],
                    "max_tokens": 1,
                    "stream": False,
                    "temperature": 0,
                    "model": MODEL,
                }
                self.assertEqual(
                    json.dumps(json.loads(body), sort_keys=True),
                    json.dumps(expected, sort_keys=True),
                )

    def test_documented_json_fence(self):
        docs = (ROOT / "docs" / "getting-started.md").read_text(encoding="utf-8")
        self.assertIn(f"\n```json\n{EXAMPLE}\n```\n", f"\n{docs}\n")

    def test_documented_browser_line(self):
        docs = (ROOT / "docs" / "getting-started.md").read_text(encoding="utf-8")
        self.assertIn(BROWSER_LINE, docs.splitlines())

    def test_run_and_report_synthetic_example(self):
        self.start_server(COUNTS)
        status, output, errors = self.invoke("run", "--set", "4")
        self.assertEqual(status, 0, errors)
        self.assertEqual(output, EXAMPLE + "\n")
        self.assert_requests(13)

        with tempfile.TemporaryDirectory() as directory:
            result = Path(directory) / "example.json"
            result.write_text(output, encoding="utf-8")
            status, report, errors = self.invoke("report", str(result))
        self.assertEqual(status, 0, errors)
        summary = json.loads(report)
        self.assertEqual(summary["group"], WINNER)
        self.assertEqual(summary["scores"][:2], [
            {"group": WINNER, "exact": 12, "error": 0},
            {"group": "Qwen4", "exact": 6, "error": 8},
        ])
        self.assertEqual(len(self.requests), 13)

    def test_invalid_sets_send_no_requests(self):
        self.start_server(())
        for value in ("-1", "50", "4.5"):
            with self.subTest(value=value):
                status, output, _ = self.invoke("run", "--set", value)
                self.assertNotEqual(status, 0)
                self.assertEqual(output, "")
                self.assertEqual(self.requests, [])

    def test_inclusive_prompt_count_limits(self):
        counts = (0, 1_000_000_000, *COUNTS[2:])
        self.start_server(counts)
        status, output, errors = self.invoke("run", "--set", "4")
        self.assertEqual(status, 0, errors)
        self.assertEqual(json.loads(output)["counts"], list(counts))
        self.assert_requests(13)

    def test_invalid_final_count_emits_no_partial_result(self):
        self.start_server((*COUNTS[:-1], 1_000_000_001))
        status, output, _ = self.invoke("run", "--set", "4")
        self.assertNotEqual(status, 0)
        self.assertEqual(output, "")
        self.assert_requests(13)

    def test_boolean_count_stops_collection(self):
        self.start_server((False,))
        status, output, _ = self.invoke("run", "--set", "4")
        self.assertNotEqual(status, 0)
        self.assertEqual(output, "")
        self.assert_requests(1)


if __name__ == "__main__":
    unittest.main()
