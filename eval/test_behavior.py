import unittest

from behavior import score, summarize


CATEGORIES = ("reasoning", "code", "multilingual", "instruction", "json",
              "knowledge", "ambiguity", "consistency")


def item(**changes):
    """Build a valid item with optional field overrides."""
    return dict({"id": "test-1", "category": "reasoning", "prompt": "Answer.",
                 "rule": "exact", "expected": "Café"}, **changes)


class BehaviorTests(unittest.TestCase):
    def test_text(self):
        self.assertIsNone(score(item(), None))
        for answer in ("Café", " \tCafe\u0301\n"):
            self.assertIs(score(item(), answer), True)
        for answer in ("", "café", "Cafe", "```Café```", "\ud800"):
            self.assertIs(score(item(), answer), False)
        self.assertIs(score(item(rule="fold", expected="Straße"), " STRASSE "), True)
        self.assertIs(score(item(rule="fold"), "CAFE\u0301"), True)
        self.assertIs(score(item(rule="fold"), "cafe"), False)

    def test_response_limits(self):
        value = "é" * 2048
        self.assertIs(score(item(expected=value), value), True)
        self.assertIs(score(item(expected=value), value + " "), False)
        for answer in (False, 0, b"text", [], {}):
            with self.assertRaises(ValueError):
                score(item(), answer)

    def test_item_validation(self):
        self.assertIs(score(item(id="a" * 40, prompt="x" * 500), "Café"), True)
        bad = [None, [], {}, item(extra=True)]
        bad.extend({k: v for k, v in item().items() if k != key} for key in item())
        for key, values in {"id": ["", "A", "a_b", "é", "a" * 41, 1],
                            "category": ["other", []], "prompt": [" \n", "x" * 501, None],
                            "rule": ["unknown", {}], "expected": ["", None, 1]}.items():
            bad.extend(item(**{key: v}) for v in values)
        for entry in bad:
            with self.assertRaises(ValueError):
                score(entry, None)

    def test_json(self):
        entry = item(rule="json", expected={"a": [1, True, None, {"b": "é"}], "c": 0})
        valid = '{"c":0,"a":[1,true,null,{"b":"\\u00e9"}]}'
        self.assertIs(score(entry, " \n" + valid + "\t"), True)
        for answer in (valid + " {}", valid[:-1], valid.replace("1", "true"),
                       valid.replace("true", "1"), valid.replace("0,", "false,"),
                       valid.replace("1", "1.0"), valid.replace("1", "1e0"),
                       valid.replace('"c":0', '"c":2,"c":0'),
                       valid.replace('"b":', '"b":0,"\\u0062":'),
                       "```json\n" + valid + "\n```", "[]", '{"a":1,}', ""):
            self.assertIs(score(entry, answer), False)
        for token in ("NaN", "Infinity", "-Infinity", '"\\ud800"', '"\\udfff"'):
            self.assertIs(score(item(rule="json", expected={"x": None}),
                                '{"x":' + token + '}'), False)
        deep = '{"x":' + "[" * 1500 + "]" * 1500 + "}"
        self.assertIs(score(entry, deep), False)

    def test_invalid_expected(self):
        for value in ([], None, "{}", {1: 2}, {"x": (1,)}, {"x": [1.0]},
                      {"x": float("nan")}, {"x": "\ud800"}, {"\udfff": 1}):
            with self.assertRaises(ValueError):
                score(item(rule="json", expected=value), "{}")
        for value in ("", "x =", "a; b", "x" * 1025, None, 1):
            with self.assertRaises(ValueError):
                score(item(rule="python", expected=value), "x")

    def test_python_structure(self):
        entry = item(rule="python", expected="a + b * 2")
        self.assertIs(score(entry, "(a+(b*2))"), True)
        for answer in ("(a+b)*2", "b*2+a", "a+b*2.0", "a+b+b", "a +", "x = 1",
                       "a+b*2; a", "```python\na+b*2\n```", "(" * 300 + "a" + ")" * 300):
            self.assertIs(score(entry, answer), False)
        self.assertIs(score(item(rule="python", expected="1 / 0"), "1/0"), True)
        self.assertIs(score(item(rule="python", expected="1"), "True"), False)
        expr = "'" + "é" * 511 + "'"
        self.assertIs(score(item(rule="python", expected=expr), expr), True)
        self.assertIs(score(item(rule="python", expected=expr), expr + " "), False)

    def test_summary(self):
        entries = [item(id=c, category=c) for c in CATEGORIES]
        answers = {c: [" Café ", "Cafe\u0301"] for c in CATEGORIES}
        counts = dict(observed=2, correct=2, missing=0, pairs=1, consistent=1)
        self.assertEqual(summarize(entries, answers), {c: counts for c in CATEGORIES})
        entries = [item(id=str(i), rule="fold") for i in range(5)]
        answers = {"0": [None, None], "1": ["Café", None], "2": ["x", " x "],
                   "3": ["CAFÉ", "Café"], "4": [None, ""]}
        self.assertEqual(summarize(entries, answers), {"reasoning": dict(
            observed=6, correct=3, missing=4, pairs=2, consistent=1)})

    def test_summary_validation(self):
        entries, answers = [item()], {"test-1": [None, None]}
        for items in ([], tuple(entries), entries * 2, [item(prompt="")]):
            with self.assertRaises(ValueError):
                summarize(items, answers)
        for responses in (None, [], {}, {"other": [None, None]}, dict(answers, extra=[]),
                          *({"test-1": v} for v in (None, "ab", (), (None, None), [],
                                                    [None], [None] * 3, [0, None]))):
            with self.assertRaises(ValueError):
                summarize(entries, responses)
