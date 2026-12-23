import copy
import json
import unittest
from collections import Counter
from unittest.mock import Mock

from build.templates import PROBES, fixture, profile


KINDS = ("user", "system", "multi", "prefill", "tools")
ROLES = {
    "user": ["user"],
    "system": ["system", "user"],
    "multi": ["user", "assistant", "user"],
    "prefill": ["user", "assistant"],
    "tools": ["user"],
}
INVALID_VARIANTS = (True, False, -1, 2, 0.0, 1.0, "0", "1", None, [], {})


def identify(**kwargs):
    if kwargs["tools"] is not None:
        return "tools"
    roles = [message["role"] for message in kwargs["messages"]]
    for kind in KINDS[:-1]:
        if roles == ROLES[kind]:
            return kind
    raise AssertionError("Unexpected message roles")


def serialize(**kwargs):
    return json.dumps(kwargs, ensure_ascii=False, sort_keys=True)


def encode_chars(text):
    return [ord(char) for char in text]


def outcome(status, count=None, delta=None):
    return {"status": status, "count": count, "delta": delta}


class FixtureTests(unittest.TestCase):
    def test_probes(self):
        self.assertIs(type(PROBES), tuple)
        self.assertEqual(PROBES, KINDS)

    def test_default_variant(self):
        for kind in KINDS:
            with self.subTest(kind=kind):
                self.assertEqual(fixture(kind), fixture(kind, 0))

    def test_structure_and_shared_user_content(self):
        for variant in (0, 1):
            user = fixture("user", variant)["messages"][0]
            for kind in KINDS:
                with self.subTest(kind=kind, variant=variant):
                    data = fixture(kind, variant)
                    self.assertIs(type(data), dict)
                    self.assertEqual(
                        set(data),
                        {
                            "messages",
                            "tools",
                            "add_generation_prompt",
                            "continue_final_message",
                        },
                    )
                    self.assertIs(data["add_generation_prompt"], kind != "prefill")
                    self.assertIs(data["continue_final_message"], kind == "prefill")
                    messages = data["messages"]
                    self.assertIs(type(messages), list)
                    self.assertEqual([m["role"] for m in messages], ROLES[kind])
                    for message in messages:
                        self.assertIs(type(message), dict)
                        self.assertEqual(set(message), {"role", "content"})
                        self.assertIsInstance(message["content"], str)
                        self.assertTrue(message["content"].strip())
                    self.assertEqual(messages[0 if kind == "prefill" else -1], user)
                    if kind != "tools":
                        self.assertIsNone(data["tools"])

    def test_variants_exercise_unicode_and_whitespace(self):
        contents = [
            fixture("user", variant)["messages"][0]["content"]
            for variant in (0, 1)
        ]
        self.assertNotEqual(contents[0], contents[1])
        self.assertTrue(any(not text.isascii() for text in contents))
        self.assertTrue(any(text != text.strip() for text in contents))
        for kind in KINDS:
            with self.subTest(kind=kind):
                self.assertNotEqual(fixture(kind, 0), fixture(kind, 1))

    def test_single_function_schema(self):
        for variant in (0, 1):
            with self.subTest(variant=variant):
                tools = fixture("tools", variant)["tools"]
                self.assertIs(type(tools), list)
                self.assertEqual(len(tools), 1)
                tool = tools[0]
                self.assertIs(type(tool), dict)
                self.assertEqual(tool["type"], "function")
                function = tool["function"]
                self.assertIs(type(function), dict)
                self.assertIsInstance(function["name"], str)
                self.assertTrue(function["name"].strip())
                parameters = function["parameters"]
                self.assertIs(type(parameters), dict)
                self.assertEqual(parameters["type"], "object")
                self.assertEqual(json.loads(json.dumps(tools)), tools)

    def test_invalid_kind(self):
        for kind in ("", "USER", "assistant", "tool", None, 0, True, [], {}):
            with self.subTest(kind=kind):
                with self.assertRaises(ValueError):
                    fixture(kind)

    def test_invalid_variant(self):
        for kind in KINDS:
            for variant in INVALID_VARIANTS:
                with self.subTest(kind=kind, variant=variant):
                    with self.assertRaises(ValueError):
                        fixture(kind, variant)

    def test_fresh_nested_values(self):
        for variant in (0, 1):
            for kind in KINDS:
                with self.subTest(kind=kind, variant=variant):
                    first = fixture(kind, variant)
                    expected = copy.deepcopy(first)
                    second = fixture(kind, variant)
                    self.assertIsNot(first, second)
                    self.assertIsNot(first["messages"], second["messages"])
                    for left, right in zip(first["messages"], second["messages"]):
                        self.assertIsNot(left, right)
                        left["content"] = "mutated"
                    first["messages"].clear()
                    first["add_generation_prompt"] = None
                    if kind == "tools":
                        schema = first["tools"][0]["function"]["parameters"]
                        schema["mutated"] = True
                        first["tools"][0]["function"]["name"] = "mutated"
                        first["tools"].clear()
                    self.assertEqual(second, expected)
                    self.assertEqual(fixture(kind, variant), expected)


class ProfileTests(unittest.TestCase):
    def assert_profile(self, actual, expected):
        self.assertIs(type(actual), dict)
        self.assertEqual(set(actual), set(KINDS))
        for kind in KINDS:
            with self.subTest(probe=kind):
                row = actual[kind]
                self.assertIs(type(row), dict)
                self.assertEqual(set(row), {"status", "count", "delta"})
                self.assertIn(
                    row["status"], ("ok", "unavailable", "unstable", "ignored")
                )
                for field in ("count", "delta"):
                    if row[field] is not None:
                        self.assertIs(type(row[field]), int)
                self.assertEqual(row, expected[kind])

    def test_complete_prompts_twice_for_each_variant(self):
        for variant in (0, 1):
            with self.subTest(variant=variant):
                rendered = []
                encoded = []

                def render(**kwargs):
                    rendered.append(copy.deepcopy(kwargs))
                    return serialize(**kwargs)

                def encode(text):
                    encoded.append(text)
                    return encode_chars(text)

                inputs = {kind: fixture(kind, variant) for kind in KINDS}
                prompts = {
                    kind: serialize(**data) for kind, data in inputs.items()
                }
                baseline = len(prompts["user"])
                expected = {
                    kind: outcome("ok", len(text), len(text) - baseline)
                    for kind, text in prompts.items()
                }
                self.assert_profile(profile(render, encode, variant), expected)
                self.assertEqual(len(rendered), 2 * len(KINDS))
                for data in inputs.values():
                    self.assertEqual(rendered.count(data), 2)
                self.assertEqual(Counter(encoded), Counter(list(prompts.values()) * 2))

    def test_default_variant(self):
        self.assertEqual(
            profile(serialize, encode_chars),
            profile(serialize, encode_chars, 0),
        )

    def test_invalid_variant_before_callbacks(self):
        for variant in INVALID_VARIANTS:
            with self.subTest(variant=variant):
                render = Mock(return_value="prompt")
                encode = Mock(return_value=[1])
                with self.assertRaises(ValueError):
                    profile(render, encode, variant)
                render.assert_not_called()
                encode.assert_not_called()

    def test_positive_negative_and_zero_deltas(self):
        ids = {
            "user": [0, 1, 2],
            "system": [0, 1, 2, 3, 4],
            "multi": [9],
            "prefill": [3, 2, 1],
            "tools": [0, 1, 2],
        }
        self.assert_profile(
            profile(identify, lambda text: list(ids[text])),
            {
                "user": outcome("ok", 3, 0),
                "system": outcome("ok", 5, 2),
                "multi": outcome("ok", 1, -2),
                "prefill": outcome("ok", 3, 0),
                "tools": outcome("ok", 3, 0),
            },
        )

    def test_ignored_tools(self):
        def render(**kwargs):
            kwargs["tools"] = None
            return serialize(**kwargs)

        for variant in (0, 1):
            with self.subTest(variant=variant):
                actual = profile(render, lambda text: [0], variant)
                expected = {kind: outcome("ok", 1, 0) for kind in KINDS}
                expected["tools"] = outcome("ignored")
                self.assert_profile(actual, expected)

    def test_all_noncontrol_prompts_ignored(self):
        expected = {kind: outcome("ignored") for kind in KINDS}
        expected["user"] = outcome("ok", 1, 0)
        self.assert_profile(profile(lambda **kwargs: "same", lambda text: [0]), expected)

    def test_exact_text_comparison_preserves_whitespace_and_unicode(self):
        prompts = {
            "user": "é",
            "system": "e\u0301",
            "multi": " é",
            "prefill": "é ",
            "tools": "é\n",
        }

        def render(**kwargs):
            return prompts[identify(**kwargs)]

        self.assert_profile(
            profile(render, lambda text: [0]),
            {kind: outcome("ok", 1, 0) for kind in KINDS},
        )

    def test_changing_render_with_identical_ids(self):
        calls = Counter()

        def render(**kwargs):
            kind = identify(**kwargs)
            calls[kind] += 1
            if kind == "system":
                return f"system-{calls[kind]}"
            return kind

        expected = {kind: outcome("ok", 1, 0) for kind in KINDS}
        expected["system"] = outcome("unstable")
        self.assert_profile(profile(render, lambda text: [0]), expected)
        self.assertEqual(calls["system"], 2)

    def test_changing_ids_with_constant_length(self):
        calls = Counter()

        def encode(text):
            calls[text] += 1
            return [0, calls[text]] if text == "multi" else [0, 1]

        expected = {kind: outcome("ok", 2, 0) for kind in KINDS}
        expected["multi"] = outcome("unstable")
        self.assert_profile(profile(identify, encode), expected)
        self.assertEqual(calls["multi"], 2)

    def test_changing_id_count(self):
        calls = Counter()

        def encode(text):
            calls[text] += 1
            return [0] * (calls[text] if text == "prefill" else 1)

        expected = {kind: outcome("ok", 1, 0) for kind in KINDS}
        expected["prefill"] = outcome("unstable")
        self.assert_profile(profile(identify, encode), expected)

    def test_unstable_control_removes_all_deltas(self):
        for changing in ("render", "encode"):
            with self.subTest(changing=changing):
                calls = Counter()

                def render(**kwargs):
                    kind = identify(**kwargs)
                    if kind == "user" and changing == "render":
                        calls["render"] += 1
                        return f"user-{calls['render']}"
                    return kind

                def encode(text):
                    if text == "user" and changing == "encode":
                        calls["encode"] += 1
                        return [calls["encode"]]
                    return [0]

                expected = {kind: outcome("ok", 1) for kind in KINDS}
                expected["user"] = outcome("unstable")
                self.assert_profile(profile(render, encode), expected)

    def test_unavailable_control_preserves_other_counts(self):
        for failing in ("render", "encode"):
            with self.subTest(failing=failing):
                def render(**kwargs):
                    kind = identify(**kwargs)
                    if kind == "user" and failing == "render":
                        raise RuntimeError("private control prompt")
                    return kind

                def encode(text):
                    if text == "user" and failing == "encode":
                        raise ValueError("private control tokenization")
                    return encode_chars(text)

                expected = {kind: outcome("ok", len(kind)) for kind in KINDS}
                expected["user"] = outcome("unavailable")
                self.assert_profile(profile(render, encode), expected)

    def test_malformed_render_isolated(self):
        for bad in ("", None, False, 0, 1.5, b"text", [], ["text"], {}, object()):
            with self.subTest(bad=bad):
                def render(**kwargs):
                    kind = identify(**kwargs)
                    return bad if kind == "system" else kind

                expected = {kind: outcome("ok", 1, 0) for kind in KINDS}
                expected["system"] = outcome("unavailable")
                self.assert_profile(profile(render, lambda text: [0]), expected)

    def test_malformed_ids_isolated(self):
        invalid = (
            None,
            False,
            0,
            1,
            "",
            "123",
            b"\x01",
            (),
            (1, 2),
            {},
            {1, 2},
            range(2),
            [],
            [True],
            [False, 0],
            [0, True],
            [-1],
            [0, -1],
            [1.0],
            [0, "1"],
            [None],
            [[1]],
            [object()],
        )
        for bad in invalid:
            with self.subTest(bad=bad):
                def encode(text):
                    return bad if text == "multi" else [0]

                expected = {kind: outcome("ok", 1, 0) for kind in KINDS}
                expected["multi"] = outcome("unavailable")
                self.assert_profile(profile(identify, encode), expected)

    def test_iterator_is_not_id_list(self):
        def encode(text):
            return iter([1, 2]) if text == "tools" else [0]

        expected = {kind: outcome("ok", 1, 0) for kind in KINDS}
        expected["tools"] = outcome("unavailable")
        self.assert_profile(profile(identify, encode), expected)

    def test_zero_and_large_nonnegative_ids(self):
        self.assert_profile(
            profile(identify, lambda text: [0, 2**100, 0]),
            {kind: outcome("ok", 3, 0) for kind in KINDS},
        )

    def test_second_attempt_failure_or_malformed_value(self):
        for stage in ("render", "encode"):
            for failure in ("exception", "empty", "invalid"):
                with self.subTest(stage=stage, failure=failure):
                    calls = Counter()

                    def response(name, valid, empty, invalid):
                        calls[name] += 1
                        if name == stage and calls[name] == 2:
                            if failure == "exception":
                                raise RuntimeError("sensitive second attempt")
                            return empty if failure == "empty" else invalid
                        return valid

                    def render(**kwargs):
                        kind = identify(**kwargs)
                        if kind == "prefill":
                            return response("render", kind, "", b"prefill")
                        return kind

                    def encode(text):
                        if text == "prefill":
                            return response("encode", [0], [], [True])
                        return [0]

                    expected = {kind: outcome("ok", 1, 0) for kind in KINDS}
                    expected["prefill"] = outcome("unavailable")
                    self.assert_profile(profile(render, encode), expected)

    def test_sensitive_errors_and_prompts_are_absent(self):
        secret = "PRIVATE_TEMPLATE_93761"

        def render(**kwargs):
            kind = identify(**kwargs)
            if kind == "system":
                raise RuntimeError(f"{secret}: {kwargs!r}")
            return secret + kind

        def encode(text):
            if text == secret + "tools":
                raise ValueError(f"failed to tokenize {text}")
            return [7, 8]

        actual = profile(render, encode)
        expected = {kind: outcome("ok", 2, 0) for kind in KINDS}
        expected["system"] = outcome("unavailable")
        expected["tools"] = outcome("unavailable")
        self.assert_profile(actual, expected)
        self.assertNotIn(secret, json.dumps(actual))

    def test_every_probe_can_fail(self):
        def fail(*args, **kwargs):
            raise RuntimeError("sensitive failure")

        expected = {kind: outcome("unavailable") for kind in KINDS}
        self.assert_profile(profile(fail, encode_chars), expected)
        self.assert_profile(profile(identify, fail), expected)

    def test_renderer_mutation_does_not_contaminate_repeated_inputs(self):
        for variant in (0, 1):
            with self.subTest(variant=variant):
                originals = {
                    kind: copy.deepcopy(fixture(kind, variant)) for kind in KINDS
                }
                received = []

                def render(**kwargs):
                    received.append(copy.deepcopy(kwargs))
                    text = serialize(**kwargs)
                    kwargs["messages"][0]["content"] = "changed"
                    kwargs["messages"].clear()
                    if kwargs["tools"] is not None:
                        kwargs["tools"][0]["function"]["parameters"].clear()
                        kwargs["tools"].clear()
                    return text

                expected = {kind: outcome("ok", 1, 0) for kind in KINDS}
                self.assert_profile(profile(render, lambda text: [0], variant), expected)
                for kind, original in originals.items():
                    self.assertEqual(received.count(original), 2)
                    self.assertEqual(fixture(kind, variant), original)

    def test_reused_mutable_id_buffer_does_not_mask_changes(self):
        buffer = []
        calls = Counter()

        def encode(text):
            calls[text] += 1
            buffer[:] = [calls[text] if text == "tools" else 0]
            return buffer

        expected = {kind: outcome("ok", 1, 0) for kind in KINDS}
        expected["tools"] = outcome("unstable")
        self.assert_profile(profile(identify, encode), expected)

    def test_results_are_independent(self):
        def encode(text):
            return [0]

        expected = {kind: outcome("ok", 1, 0) for kind in KINDS}
        first = profile(identify, encode)
        second = profile(identify, encode)
        self.assert_profile(first, expected)
        self.assert_profile(second, expected)
        first["system"]["count"] = 999
        first["user"].clear()
        del first["tools"]
        self.assertEqual(first["multi"], expected["multi"])
        self.assertEqual(first["prefill"], expected["prefill"])
        self.assert_profile(second, expected)
        self.assert_profile(profile(identify, encode), expected)


if __name__ == "__main__":
    unittest.main()
