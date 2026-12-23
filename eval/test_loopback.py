import json
import threading
import unittest
from http.server import HTTPServer, BaseHTTPRequestHandler
from collect import collect, CollectionError, _HOST

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        srv = self.server
        self.rfile.read(int(self.headers["Content-Length"]))
        srv.attempt += 1
        content = None if srv.attempt == srv.fail_at else "fixture"
        body = json.dumps({
            "choices": [{"finish_reason": "length", "message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": 11},
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=UTF-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

class LocalResponseTests(unittest.TestCase):
    def test_complete_or_abort(self):
        ref = {"prefix": "[", "suffix": "]", "probes": list("abcdefghijkl"), "sets": [list(range(12))]}
        with HTTPServer((_HOST, 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .05}, daemon=True)
            thread.start()
            try:
                for ordinal in (0, 1, 20, 39):
                    with self.subTest(ordinal=ordinal):
                        server.attempt = 0
                        server.fail_at = ordinal
                        events = []
                        args = (server.server_port, ref, ["A", "B", "C"])
                        if ordinal:
                            with self.assertRaises(CollectionError):
                                collect(*args, audit=events.append)
                        else:
                            self.assertEqual([r["counts"] for r in collect(*args, audit=events.append)], [[11]*13]*3)
                        self.assertEqual(len(events), 1)
                        e = events[0]
                        self.assertEqual(server.attempt, ordinal or 39)
                        self.assertEqual(e["attempted"], server.attempt)
                        self.assertEqual(e["received"], server.attempt)
                        self.assertEqual(e["validated"], ordinal-1 if ordinal else 39)
                        self.assertEqual(e["reason"], "invalid_content" if ordinal else "ok")
                        self.assertEqual(e["unattempted"], 39-server.attempt)
            finally:
                server.shutdown()
                thread.join()
