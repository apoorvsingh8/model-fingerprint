import importlib.util
import io
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import call, patch

from build.templates import fixture

spec = importlib.util.spec_from_file_location(
    "template_probe", Path("site/template_probe.py")
)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class TemplateProbeTests(unittest.TestCase):
    def setUp(self):
        env = {"BASE_URL": "https://example.test/v1", "MODEL": "m", "API_KEY": "k"}
        self.enterContext(patch.dict(os.environ, env, clear=True))
        self.out = self.enterContext(patch("sys.stdout", new_callable=io.StringIO))
        self.argv = self.enterContext(patch.object(sys, "argv", ["probe"]))
        self.https = self.enterContext(patch("http.client.HTTPSConnection"))
        self.sleep = self.enterContext(patch("time.sleep"))
        self.conn = self.https.return_value
        self.response = self.conn.getresponse.return_value.__enter__.return_value
        self.response.status = 200
        self.response.length = None
        self.events = []
        self.sleep.side_effect = self.events.append
        self.conn.request.side_effect = lambda *a, **kw: self.events.append(
            json.loads(kw["body"])
        )

    def reply(self, count):
        return json.dumps({
            "usage": {"prompt_tokens": count},
            "choices": [{"message": {"tool_calls": [{
                "type": "function",
                "function": {"name": "noop", "arguments": "{}"},
            }]}}],
        }).encode()

    def check_flags(self, *flags):
        self.argv.extend(flags)
        expected, rows = [], []
        counts = iter([0, 10**9, *range(2, 12)])
        replies = []
        for variant in (0, 1):
            row = {}
            for kind in ("user", "system", "multi", "prefill", "tools", "repeat"):
                if kind in ("tools", "prefill") and "--" + kind not in flags:
                    row[kind] = None
                    continue
                f = fixture("user" if kind == "repeat" else kind, variant)
                body = dict(model="m", messages=f["messages"], max_tokens=1,
                            temperature=0, stream=False)
                if kind == "tools":
                    body["tools"] = f["tools"]
                if kind == "prefill":
                    body.update(add_generation_prompt=False, continue_final_message=True)
                if expected:
                    expected.append(3.5)
                expected.append(body)
                row[kind] = next(counts)
                replies.append(self.reply(row[kind]))
            rows.append(row)
        self.response.read.side_effect = replies
        with patch.object(probe, "noop", create=True) as noop:
            probe.main()
            noop.assert_not_called()
        self.assertEqual(self.events, expected)
        self.assertEqual(self.https.call_count, len(replies))
        self.assertEqual(self.sleep.call_args_list, [call(3.5)] * (len(replies) - 1))
        self.assertEqual(self.out.getvalue(),
                         "TEMPLATE v1 " + json.dumps(rows, separators=(",", ":")) + "\n")

    def test_default(self):
        self.check_flags()

    def test_tools(self):
        self.check_flags("--tools")

    def test_prefill(self):
        self.check_flags("--prefill")

    def test_both(self):
        self.check_flags("--tools", "--prefill")

    def test_unknown_flag(self):
        self.argv.append("--bad")
        with self.assertRaises(ValueError):
            probe.main()
        self.https.assert_not_called()

    def test_invalid_counts(self):
        for count in (-1, 10**9 + 1, True, 1.5, "1", None):
            self.response.read.return_value = self.reply(count)
            with self.subTest(count=count), self.assertRaises(ValueError):
                probe.main()
        self.assertEqual(self.out.getvalue(), "")
        self.sleep.assert_not_called()


if __name__ == "__main__":
    unittest.main()
