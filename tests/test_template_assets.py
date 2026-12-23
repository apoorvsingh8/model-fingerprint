import builtins
import hashlib
import importlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, call, patch

from build.template_assets import load


class TemplateAssetsTests(unittest.TestCase):
    REPO = "namespace/model"
    REVISION = "0123456789abcdef0123456789abcdef01234567"
    CONFIG = "tokenizer_config.json"
    TOKENIZER = "tokenizer.json"
    COMPAT_TOKENIZER = "tokenizer-compat/tokenizer.json"
    TEMPLATE = "chat_template.jinja"
    COMPAT_TEMPLATE = "tokenizer-compat/chat_template.jinja"
    INLINE = "PRIVATE_INLINE_TEMPLATE_71c2 {{ messages }}"
    STANDALONE = "PRIVATE_STANDALONE_TEMPLATE_82d3 {{ messages }}"
    TOKENIZER_JSON = '{"version":"1.0","model":{"type":"WordLevel","vocab":{}}}'
    SECRET = "PRIVATE_ASSET_CONTENT_94e5"

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.cache = self.root / "private-cache-63af"
        self.repo = self.cache / self.REPO
        self.repo.mkdir(parents=True)
        self.source = {
            "repo": self.REPO,
            "revision": self.REVISION,
            "files": {},
        }
        self.write_config({"chat_template": self.INLINE})
        self.write_asset(self.TOKENIZER, self.TOKENIZER_JSON)

        self.tokenizer = Mock(spec=["no_truncation", "no_padding", "encode"])
        self.tokenizer.encode.return_value = SimpleNamespace(ids=[17, 0, 42, 42])
        self.from_str = Mock(return_value=self.tokenizer)
        self.render_jinja = Mock(return_value=(["rendered conversation"], [[]]))

        tokenizers = ModuleType("tokenizers")
        tokenizers.Tokenizer = type(
            "Tokenizer", (), {"from_str": staticmethod(self.from_str)}
        )
        transformers = ModuleType("transformers")
        transformers.__path__ = []
        transformers.__version__ = "5.27.1"
        utils = ModuleType("transformers.utils")
        utils.__path__ = []
        chat = ModuleType("transformers.utils.chat_template_utils")
        chat.render_jinja_template = self.render_jinja
        transformers.utils = utils
        utils.chat_template_utils = chat

        modules = patch.dict(
            sys.modules,
            {
                "tokenizers": tokenizers,
                "transformers": transformers,
                "transformers.utils": utils,
                "transformers.utils.chat_template_utils": chat,
            },
        )
        modules.start()
        self.addCleanup(modules.stop)

    @staticmethod
    def digest(data):
        return hashlib.sha256(data).hexdigest()

    def write_asset(self, name, content, *, pin=True):
        data = content.encode("utf-8") if isinstance(content, str) else content
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        if pin:
            self.source["files"][name] = self.digest(data)
        return path

    def write_config(self, config):
        self.write_asset(self.CONFIG, json.dumps(config, ensure_ascii=False))

    def assert_safe_error(self, error, *secrets):
        for value in (
            str(self.root),
            str(self.cache),
            str(self.repo),
            self.cache.name,
            self.REPO,
            self.SECRET,
            self.INLINE,
            self.STANDALONE,
            *secrets,
        ):
            if value:
                self.assertNotIn(value, str(error))
                self.assertNotIn(value, repr(error))

    def assert_rejected_before_import(self, source, *secrets):
        imported = []
        original_import = builtins.__import__
        original_import_module = importlib.import_module

        def record(name):
            if name.split(".", 1)[0] in {
                "tokenizers",
                "transformers",
                "huggingface_hub",
            }:
                imported.append(name)

        def watched_import(name, *args, **kwargs):
            record(name)
            return original_import(name, *args, **kwargs)

        def watched_import_module(name, *args, **kwargs):
            record(name)
            return original_import_module(name, *args, **kwargs)

        with patch.object(builtins, "__import__", watched_import), patch.object(
            importlib, "import_module", watched_import_module
        ):
            with self.assertRaises(Exception) as caught:
                load(source, self.cache)

        self.assertEqual(imported, [])
        self.from_str.assert_not_called()
        self.render_jinja.assert_not_called()
        self.assertEqual(self.tokenizer.mock_calls, [])
        self.assert_safe_error(caught.exception, *secrets)

    def assert_template(self, expected):
        render, encode = load(self.source, self.cache)
        self.assertTrue(callable(render))
        self.assertTrue(callable(encode))
        result = render(
            messages=[{"role": "user", "content": "hello"}],
            tools=None,
            add_generation_prompt=False,
            continue_final_message=False,
        )
        self.assertEqual(result, "rendered conversation")
        self.assertEqual(self.render_jinja.call_args.kwargs["chat_template"], expected)

    def make_symlink(self, link, target):
        try:
            link.symlink_to(target, target_is_directory=target.is_dir())
        except (OSError, NotImplementedError) as error:
            self.skipTest(f"Symlinks unavailable on this platform ({type(error).__name__})")

    def test_inline_template(self):
        self.assert_template(self.INLINE)

    def test_pinned_standalone_overrides_inline(self):
        self.write_asset(self.TEMPLATE, self.STANDALONE)
        self.assert_template(self.STANDALONE)

    def test_standalone_without_inline(self):
        self.write_config({})
        self.write_asset(self.TEMPLATE, self.STANDALONE)
        self.assert_template(self.STANDALONE)

    def test_unpinned_standalone_is_ignored(self):
        self.write_asset(self.TEMPLATE, self.STANDALONE, pin=False)
        self.assert_template(self.INLINE)

    def test_named_templates_select_explicit_default(self):
        for templates in (
            {"other": self.SECRET, "default": self.INLINE},
            [
                {"name": "other", "template": self.SECRET},
                {"name": "default", "template": self.INLINE},
            ],
        ):
            with self.subTest(templates=type(templates).__name__):
                self.write_config({"chat_template": templates})
                self.assert_template(self.INLINE)

    def test_missing_or_unknown_template_fails_closed(self):
        for config in (
            {},
            {"chat_template": None},
            {"chat_template": 17},
            {"chat_template": []},
            {"chat_template": {}},
            {"chat_template": {"other": self.SECRET}},
            {"chat_template": [{"name": "other", "template": self.SECRET}]},
            {"chat_template": [{"name": "default"}]},
            {"chat_template": [{"name": "default", "template": 42}]},
            {"chat_template": {"default": {"template": self.SECRET}}},
        ):
            with self.subTest(config=config):
                self.write_config(config)
                self.assert_rejected_before_import(self.source)

    def test_compat_tokenizer_uses_matching_pinned_standalone(self):
        del self.source["files"][self.TOKENIZER]
        compat_json = '{"version":"1.0","model":{"type":"BPE","vocab":{}}}'
        self.write_asset(self.COMPAT_TOKENIZER, compat_json)
        self.write_asset(self.COMPAT_TEMPLATE, self.STANDALONE)
        self.write_asset(self.TEMPLATE, self.SECRET, pin=False)
        self.assert_template(self.STANDALONE)
        self.from_str.assert_called_once_with(compat_json)

    def test_compat_tokenizer_falls_back_to_inline(self):
        del self.source["files"][self.TOKENIZER]
        self.write_asset(self.COMPAT_TOKENIZER, self.TOKENIZER_JSON)
        self.write_asset(self.COMPAT_TEMPLATE, self.SECRET, pin=False)
        self.assert_template(self.INLINE)
        self.from_str.assert_called_once_with(self.TOKENIZER_JSON)

    def test_primary_tokenizer_preferred_when_both_pinned(self):
        self.write_asset(self.COMPAT_TOKENIZER, '{"version":"1.0","model":null}')
        self.assert_template(self.INLINE)
        self.from_str.assert_called_once_with(self.TOKENIZER_JSON)

    def test_unexpected_batch_size_rejected(self):
        render, _ = load(self.source, self.cache)
        for batch in ([], ["one", "two"]):
            self.render_jinja.return_value = (batch, [])
            with self.assertRaises(ValueError):
                render(messages=[{"role": "user", "content": "test"}], tools=None,
                       add_generation_prompt=True, continue_final_message=False)

    def test_render_preserves_roles_tools_flags_and_special_tokens(self):
        self.write_config(
            {
                "chat_template": self.INLINE,
                "bos_token": "<bos>",
                "eos_token": {"content": "<eos>", "special": True},
                "unk_token": {"content": "<unk>"},
                "pad_token": "<pad>",
                "unrelated_config": self.SECRET,
            }
        )
        messages = [
            {"role": "system", "content": "system instruction"},
            {"role": "developer", "content": "developer instruction"},
            {"role": "user", "content": "question"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "type": "function",
                        "id": "call_1",
                        "function": {"name": "lookup", "arguments": {"key": "x"}},
                    }
                ],
            },
            {"role": "tool", "tool_call_id": "call_1", "content": "result"},
            {"role": "assistant", "content": "partial answer"},
        ]
        tools = [
            {
                "type": "function",
                "function": {
                    "name": "lookup",
                    "parameters": {"type": "object", "properties": {}},
                },
            }
        ]
        render, _ = load(self.source, self.cache)
        self.render_jinja.assert_not_called()
        self.render_jinja.return_value = (["first result"], [[(1, 2)]])
        for generation, continuation, supplied_tools in (
            (False, False, None),
            (True, False, tools),
            (False, True, []),
        ):
            with self.subTest(generation=generation, continuation=continuation):
                self.render_jinja.reset_mock()
                result = render(
                    messages=messages,
                    tools=supplied_tools,
                    add_generation_prompt=generation,
                    continue_final_message=continuation,
                )
                self.assertEqual(result, "first result")
                self.render_jinja.assert_called_once_with(
                    conversations=[messages],
                    tools=supplied_tools,
                    chat_template=self.INLINE,
                    add_generation_prompt=generation,
                    continue_final_message=continuation,
                    bos_token="<bos>",
                    eos_token="<eos>",
                    unk_token="<unk>",
                    pad_token="<pad>",
                )

    def test_render_is_keyword_only(self):
        render, _ = load(self.source, self.cache)
        with self.assertRaises(TypeError):
            render([], None, False, False)
        self.render_jinja.assert_not_called()

    def test_encode_disables_padding_truncation_and_special_tokens(self):
        _, encode = load(self.source, self.cache)
        self.from_str.assert_called_once_with(self.TOKENIZER_JSON)
        self.tokenizer.no_truncation.assert_called_once_with()
        self.tokenizer.no_padding.assert_called_once_with()
        self.tokenizer.encode.assert_not_called()
        self.assertCountEqual(
            self.tokenizer.mock_calls, [call.no_truncation(), call.no_padding()]
        )
        for text, ids in (
            ("", []),
            (" \n café 🦊\x00", [0, 7, 7, 101]),
            ("very long input " * 4096, list(range(8192))),
        ):
            with self.subTest(length=len(text)):
                self.tokenizer.encode.return_value = SimpleNamespace(ids=ids)
                self.assertEqual(encode(text), ids)
                self.tokenizer.encode.assert_called_once_with(
                    text, add_special_tokens=False
                )
                self.tokenizer.encode.reset_mock()
        self.render_jinja.assert_not_called()

    def test_malformed_source_and_missing_fields(self):
        for source in (None, [], "source", 12, {}, True):
            with self.subTest(source=source):
                self.assert_rejected_before_import(source)
        for key in ("repo", "revision", "files"):
            with self.subTest(missing=key):
                source = dict(self.source)
                del source[key]
                self.assert_rejected_before_import(source)

    def test_malformed_repo(self):
        for repo in (
            None,
            123,
            "",
            "model",
            "/model",
            "namespace/",
            "namespace//model",
            "namespace/model/extra",
            "namespace/.",
            "./model",
            "namespace\\model",
            "https://example.invalid/model",
        ):
            with self.subTest(repo=repo):
                self.assert_rejected_before_import(dict(self.source, repo=repo))

    def test_revision_requires_exactly_40_lowercase_hex_characters(self):
        for revision in (
            None,
            40,
            "",
            "main",
            "a" * 39,
            "a" * 41,
            "A" * 40,
            "g" + "0" * 39,
            self.REVISION + "\n",
            " " + self.REVISION,
        ):
            with self.subTest(revision=revision):
                self.assert_rejected_before_import(dict(self.source, revision=revision))

    def test_malformed_files_map(self):
        for files in (None, [], [self.CONFIG], "", 1, {}, {1: "0" * 64}):
            with self.subTest(files=files):
                self.assert_rejected_before_import(dict(self.source, files=files))

    def test_hash_requires_exactly_64_lowercase_hex_characters(self):
        valid = self.source["files"][self.TOKENIZER]
        for value in (
            None,
            64,
            [],
            "",
            valid[:-1],
            valid + "0",
            valid.upper(),
            "z" + valid[1:],
            valid + "\n",
            " " + valid,
            "sha256:" + valid,
        ):
            with self.subTest(value=value):
                files = dict(self.source["files"])
                files[self.TOKENIZER] = value
                self.assert_rejected_before_import(dict(self.source, files=files))

    def test_missing_required_pins_even_when_files_exist(self):
        for name in (self.CONFIG, self.TOKENIZER):
            with self.subTest(name=name):
                files = dict(self.source["files"])
                del files[name]
                self.assert_rejected_before_import(dict(self.source, files=files))

    def test_missing_pinned_assets(self):
        self.write_asset(self.TEMPLATE, self.STANDALONE)
        for name in (self.CONFIG, self.TOKENIZER, self.TEMPLATE):
            with self.subTest(name=name):
                path = self.repo / name
                data = path.read_bytes()
                path.unlink()
                try:
                    self.assert_rejected_before_import(self.source, str(path))
                finally:
                    path.write_bytes(data)

    def test_mismatched_hashes_fail_before_imports(self):
        self.write_asset(self.TEMPLATE, self.STANDALONE)
        for name in (self.CONFIG, self.TOKENIZER, self.TEMPLATE):
            with self.subTest(name=name):
                files = dict(self.source["files"])
                digest = files[name]
                files[name] = ("1" if digest[0] == "0" else "0") + digest[1:]
                self.assert_rejected_before_import(dict(self.source, files=files))

    def test_compat_hash_mismatches_fail_before_imports(self):
        del self.source["files"][self.TOKENIZER]
        self.write_asset(self.COMPAT_TOKENIZER, self.TOKENIZER_JSON)
        self.write_asset(self.COMPAT_TEMPLATE, self.STANDALONE)
        for name in (self.COMPAT_TOKENIZER, self.COMPAT_TEMPLATE):
            with self.subTest(name=name):
                files = dict(self.source["files"])
                files[name] = "0" * 64
                self.assert_rejected_before_import(dict(self.source, files=files))

    def test_bad_primary_hash_cannot_fall_back_to_compat(self):
        self.write_asset(self.COMPAT_TOKENIZER, self.TOKENIZER_JSON)
        self.source["files"][self.TOKENIZER] = "0" * 64
        self.assert_rejected_before_import(self.source)

    def test_hash_is_over_original_bytes(self):
        template = "café\r\n{{ messages }}\r\n"
        self.write_asset(self.TEMPLATE, template)
        self.source["files"][self.TEMPLATE] = self.digest(
            template.replace("\r\n", "\n").encode("utf-8")
        )
        self.assert_rejected_before_import(self.source, template)

    def test_malformed_config_fails_before_imports(self):
        for content in (
            b"\xff\xfe",
            '{"chat_template": "' + self.SECRET,
            json.dumps([self.SECRET]),
            json.dumps(self.SECRET),
            "null",
            "true",
        ):
            with self.subTest(content=content):
                self.write_asset(self.CONFIG, content)
                self.assert_rejected_before_import(self.source)

    def test_unknown_and_traversing_filenames_are_rejected(self):
        outside = self.root / "private-outside-71b6"
        outside.write_text(self.SECRET, encoding="utf-8")
        for name in (
            "tokenizer.py",
            "config.json",
            "other/chat_template.jinja",
            "../tokenizer.json",
            "../../private-outside-71b6",
            "../../../private-outside-71b6",
            "tokenizer-compat/../tokenizer.json",
            "./tokenizer.json",
            "tokenizer-compat//tokenizer.json",
            "..\\tokenizer.json",
            "C:\\private\\tokenizer.json",
            str(outside),
        ):
            with self.subTest(name=name):
                files = dict(self.source["files"])
                files[name] = self.digest(outside.read_bytes())
                self.assert_rejected_before_import(
                    dict(self.source, files=files), str(outside)
                )

    def test_repo_traversal_cannot_select_valid_assets_outside_cache(self):
        outside = self.root / "private-outside-3af1"
        outside.mkdir()
        for name in (self.CONFIG, self.TOKENIZER):
            (outside / name).write_bytes((self.repo / name).read_bytes())
        for repo in (
            "../private-outside-3af1",
            "namespace/../../private-outside-3af1",
            "..\\private-outside-3af1",
            str(outside),
        ):
            with self.subTest(repo=repo):
                self.assert_rejected_before_import(
                    dict(self.source, repo=repo), str(outside)
                )

    def test_file_symlink_escape_with_matching_hash(self):
        self.write_asset(self.TEMPLATE, self.STANDALONE)
        for name in (self.CONFIG, self.TOKENIZER, self.TEMPLATE):
            with self.subTest(name=name):
                path = self.repo / name
                outside = self.root / ("private-external-" + name)
                path.rename(outside)
                try:
                    self.make_symlink(path, outside)
                    self.assert_rejected_before_import(self.source, str(outside))
                finally:
                    if path.is_symlink():
                        path.unlink()
                    outside.rename(path)

    def test_repo_directory_symlink_escape_with_matching_hashes(self):
        outside = self.root / "private-external-repo"
        self.repo.rename(outside)
        self.make_symlink(self.repo, outside)
        self.assert_rejected_before_import(self.source, str(outside))

    def test_compat_directory_symlink_escape_with_matching_hashes(self):
        del self.source["files"][self.TOKENIZER]
        self.write_asset(self.COMPAT_TOKENIZER, self.TOKENIZER_JSON)
        self.write_asset(self.COMPAT_TEMPLATE, self.STANDALONE)
        directory = self.repo / "tokenizer-compat"
        outside = self.root / "private-external-compat"
        directory.rename(outside)
        self.make_symlink(directory, outside)
        self.assert_rejected_before_import(self.source, str(outside))

    def test_tokenizer_load_error_does_not_expose_asset_or_path(self):
        self.from_str.side_effect = ValueError(
            f"{self.SECRET} {self.repo / self.TOKENIZER} {self.TOKENIZER_JSON}"
        )
        with self.assertRaises(Exception) as caught:
            load(self.source, self.cache)
        self.from_str.assert_called_once_with(self.TOKENIZER_JSON)
        self.assert_safe_error(caught.exception, self.TOKENIZER_JSON)

    def test_render_error_does_not_expose_prompt_template_or_path(self):
        render, _ = load(self.source, self.cache)
        prompt = "PRIVATE_USER_PROMPT_1f2a"
        self.render_jinja.side_effect = RuntimeError(
            f"{prompt} {self.INLINE} {self.repo / self.CONFIG}"
        )
        with self.assertRaises(Exception) as caught:
            render(
                messages=[{"role": "user", "content": prompt}],
                tools=None,
                add_generation_prompt=True,
                continue_final_message=False,
            )
        self.render_jinja.assert_called_once()
        self.assert_safe_error(caught.exception, prompt)

    def test_encode_error_does_not_expose_text_or_path(self):
        _, encode = load(self.source, self.cache)
        prompt = "PRIVATE_ENCODE_INPUT_2b3c"
        self.tokenizer.encode.side_effect = RuntimeError(
            f"{prompt} {self.repo / self.TOKENIZER}"
        )
        with self.assertRaises(Exception) as caught:
            encode(prompt)
        self.tokenizer.encode.assert_called_once_with(prompt, add_special_tokens=False)
        self.assert_safe_error(caught.exception, prompt)


if __name__ == "__main__":
    unittest.main()
