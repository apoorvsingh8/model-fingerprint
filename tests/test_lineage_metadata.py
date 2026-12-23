import hashlib
import json
import unittest

from build.lineage_metadata import extract


REPO = "org/example"
REVISION = "a" * 40


def config_bytes(config):
    return json.dumps(config, ensure_ascii=False).encode("utf-8")


def card_bytes(front_matter, body=""):
    return f"---\n{front_matter}\n---\n{body}".encode("utf-8")


class LineageMetadataTests(unittest.TestCase):
    def extract_files(self, files):
        original = dict(files)
        result = extract(REPO, REVISION, files)
        self.assertEqual(files, original)
        self.assertIsInstance(result, dict)
        self.assertEqual(result["repo"], REPO)
        self.assertEqual(result["revision"], REVISION)
        self.assertEqual(
            result["sources"],
            {
                name: hashlib.sha256(data).hexdigest()
                for name, data in original.items()
            },
        )
        return result

    def assert_unknown(self, result, *fields):
        for field in fields:
            with self.subTest(field=field):
                value = result.get(field)
                if field in ("parents", "modality_signals"):
                    self.assertIn(value, (None, []))
                else:
                    self.assertIn(value, (None, ""))

    def assert_rejected_or_unknown(self, files, *fields):
        try:
            result = extract(REPO, REVISION, dict(files))
        except ValueError:
            return
        self.assertIsInstance(result, dict)
        self.assert_unknown(result, *fields)

    def assert_context(self, result, expected, source):
        self.assertIs(type(result["context"]), int)
        self.assertEqual(result["context"], expected)
        self.assertEqual(result["context_source"], source)

    def assert_signals(self, result, expected):
        self.assertIsInstance(result["modality_signals"], list)
        self.assertCountEqual(result["modality_signals"], expected)

    def test_complete_metadata(self):
        files = {
            "config.json": config_bytes(
                {
                    "model_type": "example_v2",
                    "max_position_embeddings": 4096,
                    "text_config": {
                        "model_type": "inner_text",
                        "max_position_embeddings": 32768,
                    },
                    "vision_config": {"image_size": 224},
                    "audio_config": {"sample_rate": 16000},
                }
            ),
            "README.md": card_bytes(
                "license: apache-2.0\n"
                "base_model: upstream/Example-7B\n"
                "base_model_relation: finetune",
                "# Example\n\nA model card.\n",
            ),
            "LICENSE": b"Example license text.\r\n",
        }
        result = self.extract_files(files)
        self.assertEqual(result["architecture"], "example_v2")
        self.assert_context(
            result, 32768, "text_config.max_position_embeddings"
        )
        self.assert_signals(
            result, ["vision_config", "audio_config", "text_config"]
        )
        self.assertEqual(result["license"], "apache-2.0")
        self.assertEqual(result["parents"], ["upstream/Example-7B"])
        self.assertEqual(result["relation"], "finetune")

    def test_no_files(self):
        result = self.extract_files({})
        self.assert_unknown(
            result,
            "architecture",
            "context",
            "context_source",
            "modality_signals",
            "license",
            "parents",
            "relation",
        )

    def test_empty_config_and_card(self):
        result = self.extract_files(
            {"config.json": b"{}", "README.md": b"", "LICENSE": b""}
        )
        self.assert_unknown(
            result,
            "architecture",
            "context",
            "context_source",
            "modality_signals",
            "license",
            "parents",
            "relation",
        )

    def test_source_hashes_cover_original_bytes(self):
        files = {
            "config.json": b'{ "model_type" : "example" }\r\n',
            "README.md": "# Café\r\n\r\nModel card.  \r\n".encode("utf-8"),
            "LICENSE": b"MIT License\r\nCopyright 2026\r\n",
        }
        first = self.extract_files(files)
        second = self.extract_files(dict(reversed(list(files.items()))))
        self.assertEqual(first, second)
        changed = dict(files)
        changed["README.md"] = files["README.md"].replace(b"\r\n", b"\n")
        third = self.extract_files(changed)
        self.assertNotEqual(
            first["sources"]["README.md"], third["sources"]["README.md"]
        )
        for name in ("config.json", "LICENSE"):
            self.assertEqual(first["sources"][name], third["sources"][name])

    def test_license_file_alone_does_not_supply_card_metadata(self):
        result = self.extract_files(
            {
                "LICENSE": (
                    b"MIT License\nlicense: mit\nbase_model: wrong/model\n"
                    b"base_model_relation: merge\n"
                )
            }
        )
        self.assert_unknown(result, "license", "parents", "relation")

    def test_root_context_without_text_config(self):
        result = self.extract_files(
            {
                "config.json": config_bytes(
                    {"model_type": "decoder", "max_position_embeddings": 8192}
                )
            }
        )
        self.assertEqual(result["architecture"], "decoder")
        self.assert_context(result, 8192, "max_position_embeddings")
        self.assert_unknown(result, "modality_signals", "license", "parents", "relation")

    def test_smallest_positive_context(self):
        for config, source in (
            ({"max_position_embeddings": 1}, "max_position_embeddings"),
            (
                {
                    "max_position_embeddings": 65536,
                    "text_config": {"max_position_embeddings": 1},
                },
                "text_config.max_position_embeddings",
            ),
        ):
            with self.subTest(config=config):
                result = self.extract_files({"config.json": config_bytes(config)})
                self.assert_context(result, 1, source)

    def test_nested_context_without_root_context(self):
        result = self.extract_files(
            {
                "config.json": config_bytes(
                    {"text_config": {"max_position_embeddings": 131072}}
                )
            }
        )
        self.assert_context(
            result, 131072, "text_config.max_position_embeddings"
        )
        self.assert_signals(result, ["text_config"])

    def test_invalid_nested_context_falls_back_to_root(self):
        for value in (None, False, True, 0, -1, 1.5, 4096.0, "4096", [], {}):
            with self.subTest(value=value):
                config = {
                    "max_position_embeddings": 2048,
                    "text_config": {"max_position_embeddings": value},
                }
                result = self.extract_files({"config.json": config_bytes(config)})
                self.assert_context(result, 2048, "max_position_embeddings")
                self.assert_signals(result, ["text_config"])

    def test_missing_nested_context_falls_back_to_root(self):
        for text_config in ({}, {"hidden_size": 128}, None):
            with self.subTest(text_config=text_config):
                config = {
                    "max_position_embeddings": 512,
                    "text_config": text_config,
                }
                result = self.extract_files({"config.json": config_bytes(config)})
                self.assert_context(result, 512, "max_position_embeddings")

    def test_invalid_root_context_is_unknown(self):
        for value in (None, False, True, 0, -256, 2.5, 512.0, "512", [], {}):
            with self.subTest(value=value):
                self.assert_rejected_or_unknown(
                    {
                        "config.json": config_bytes(
                            {"max_position_embeddings": value}
                        )
                    },
                    "context",
                    "context_source",
                )

    def test_unrelated_context_and_architecture_fields_are_ignored(self):
        config = {
            "architectures": ["ExampleForCausalLM"],
            "model_max_length": 4096,
            "max_length": 1024,
            "n_positions": 2048,
            "text_config": {"model_type": "nested_decoder"},
            "vision_config": {"max_position_embeddings": 256},
            "audio_config": {"max_position_embeddings": 512},
        }
        result = self.extract_files({"config.json": config_bytes(config)})
        self.assert_unknown(result, "architecture", "context", "context_source")
        self.assert_signals(
            result, ["text_config", "vision_config", "audio_config"]
        )

    def test_invalid_model_type(self):
        for value in (None, "", "   ", False, 17, ["decoder"], {"name": "decoder"}):
            with self.subTest(value=value):
                self.assert_rejected_or_unknown(
                    {"config.json": config_bytes({"model_type": value})},
                    "architecture",
                )

    def test_only_nonempty_modality_dictionaries_count(self):
        config = {
            "vision_config": {},
            "audio_config": None,
            "text_config": {"enabled": False},
            "video_config": {"frames": 16},
            "vision_enabled": True,
            "other": {"audio_config": {"sample_rate": 16000}},
        }
        result = self.extract_files({"config.json": config_bytes(config)})
        self.assert_signals(result, ["text_config"])

    def test_each_modality_independently(self):
        for key in ("vision_config", "audio_config", "text_config"):
            with self.subTest(key=key):
                config = {key: {"hidden_size": 64}}
                result = self.extract_files({"config.json": config_bytes(config)})
                self.assert_signals(result, [key])

    def test_non_dictionary_modality_values_do_not_count(self):
        for value in (True, False, 1, "enabled", [], ["decoder"]):
            with self.subTest(value=value):
                config = {
                    "vision_config": value,
                    "audio_config": value,
                    "text_config": value,
                }
                self.assert_rejected_or_unknown(
                    {"config.json": config_bytes(config)}, "modality_signals"
                )

    def test_malformed_config(self):
        for raw in (
            b"",
            b"{",
            b'{"model_type": "decoder",}',
            b'{"model_type": "decoder"} trailing',
            b'{"model_type": "\xff"}',
            b"null",
            b"true",
            b"[]",
            b'"decoder"',
        ):
            with self.subTest(raw=raw):
                self.assert_rejected_or_unknown(
                    {"config.json": raw},
                    "architecture",
                    "context",
                    "context_source",
                    "modality_signals",
                )

    def test_duplicate_config_fields_are_ambiguous(self):
        cases = (
            (
                b'{"model_type":"first","model_type":"second"}',
                ("architecture",),
            ),
            (
                b'{"max_position_embeddings":512,"max_position_embeddings":1024}',
                ("context", "context_source"),
            ),
            (
                b'{"text_config":{"max_position_embeddings":512,'
                b'"max_position_embeddings":1024}}',
                ("context", "context_source"),
            ),
            (
                b'{"vision_config":{},"vision_config":{"image_size":224}}',
                ("modality_signals",),
            ),
        )
        for raw, fields in cases:
            with self.subTest(raw=raw):
                self.assert_rejected_or_unknown({"config.json": raw}, *fields)

    def test_scalar_parent_and_license_without_config(self):
        result = self.extract_files(
            {
                "README.md": card_bytes(
                    "license: mit\nbase_model: Owner-1/Model_v2.0"
                )
            }
        )
        self.assertEqual(result["license"], "mit")
        self.assertEqual(result["parents"], ["Owner-1/Model_v2.0"])
        self.assert_unknown(
            result, "architecture", "context", "context_source", "relation"
        )

    def test_block_list_parents(self):
        result = self.extract_files(
            {
                "README.md": card_bytes(
                    "base_model:\n"
                    "  - first-org/Model-A\n"
                    "  - second_org/Model-B.2\n"
                    "base_model_relation: merge\n"
                    "license: apache-2.0"
                )
            }
        )
        self.assertEqual(
            result["parents"], ["first-org/Model-A", "second_org/Model-B.2"]
        )
        self.assertEqual(result["relation"], "merge")
        self.assertEqual(result["license"], "apache-2.0")

    def test_single_item_block_list(self):
        result = self.extract_files(
            {"README.md": card_bytes("base_model:\n  - upstream/model")}
        )
        self.assertEqual(result["parents"], ["upstream/model"])

    def test_body_without_front_matter_is_ignored(self):
        bodies = (
            "license: mit\nbase_model: wrong/model\nbase_model_relation: merge\n",
            "# Example\n\n---\nlicense: mit\nbase_model: wrong/model\n---\n",
            "```yaml\n---\nlicense: mit\nbase_model: wrong/model\n---\n```\n",
            "Derived from upstream/model under the Apache-2.0 license.\n",
            "# Example\n\nbase_model:\n  - wrong/model\n",
        )
        for body in bodies:
            with self.subTest(body=body):
                result = self.extract_files({"README.md": body.encode("utf-8")})
                self.assert_unknown(result, "license", "parents", "relation")

    def test_body_cannot_override_front_matter(self):
        result = self.extract_files(
            {
                "README.md": card_bytes(
                    "license: mit\n"
                    "base_model: correct/model\n"
                    "base_model_relation: finetune",
                    "license: apache-2.0\n"
                    "base_model: wrong/model\n"
                    "base_model_relation: merge\n"
                    "---\n"
                    "base_model: also/wrong\n"
                    "---\n",
                )
            }
        )
        self.assertEqual(result["license"], "mit")
        self.assertEqual(result["parents"], ["correct/model"])
        self.assertEqual(result["relation"], "finetune")

    def test_unrelated_front_matter_does_not_enable_body_metadata(self):
        result = self.extract_files(
            {
                "README.md": card_bytes(
                    "language: en\ntags:\n  - example",
                    "license: mit\nbase_model: wrong/model\n"
                    "base_model_relation: merge\n",
                )
            }
        )
        self.assert_unknown(result, "license", "parents", "relation")

    def test_fields_inside_nested_mapping_are_not_root_metadata(self):
        self.assert_rejected_or_unknown(
            {
                "README.md": card_bytes(
                    "metadata:\n"
                    "  license: mit\n"
                    "  base_model: wrong/model\n"
                    "  base_model_relation: merge"
                )
            },
            "license",
            "parents",
            "relation",
        )

    def test_comments_are_not_metadata(self):
        result = self.extract_files(
            {
                "README.md": card_bytes(
                    "# license: mit\n"
                    "# base_model: wrong/model\n"
                    "# base_model_relation: merge\n"
                    "language: en"
                )
            }
        )
        self.assert_unknown(result, "license", "parents", "relation")

    def test_unrecognized_relation_is_unknown(self):
        result = self.extract_files(
            {
                "README.md": card_bytes(
                    "base_model: upstream/model\n"
                    "base_model_relation: completely-unknown"
                )
            }
        )
        self.assertEqual(result["parents"], ["upstream/model"])
        self.assert_unknown(result, "relation")

    def test_empty_and_null_front_matter_values(self):
        for value in ("", "null", "~", '""', "''"):
            with self.subTest(value=value):
                self.assert_rejected_or_unknown(
                    {
                        "README.md": card_bytes(
                            f"license: {value}\n"
                            f"base_model: {value}\n"
                            f"base_model_relation: {value}"
                        )
                    },
                    "license",
                    "parents",
                    "relation",
                )

    def test_invalid_parent_names(self):
        invalid_names = (
            "model",
            "/model",
            "owner/",
            "/owner/model",
            "owner/model/",
            "owner/model/extra",
            "owner//model",
            "../model",
            "owner/..",
            "owner/../model",
            "owner/model..v2",
            "owner/model--v2",
            "owner/.model",
            "owner/model.",
            "owner/-model",
            "owner/model-",
            "owner/model.git",
            "owner/model@main",
            "owner/model?revision=main",
            "owner/model#fragment",
            "owner/model with spaces",
            "owner name/model",
            "owner\\model",
            "https://huggingface.co/owner/model",
            "hf://owner/model",
            "owner/model, other/model",
        )
        for name in invalid_names:
            for field in (f"base_model: {name}", f"base_model:\n  - {name}"):
                with self.subTest(field=field):
                    self.assert_rejected_or_unknown(
                        {"README.md": card_bytes(field)}, "parents"
                    )

    def test_malformed_parent_structures(self):
        for field in (
            "base_model:\n  name: owner/model",
            "base_model:\n  - name: owner/model",
            "base_model:\n  -",
            "base_model: true",
            "base_model: 123",
            "base_model: {name: owner/model}",
            "base_model: 'owner/model",
            'base_model: "owner/model',
        ):
            with self.subTest(field=field):
                self.assert_rejected_or_unknown(
                    {"README.md": card_bytes(field)}, "parents"
                )

    def test_invalid_license_values(self):
        for value in (
            "Apache License Version 2.0",
            "https://example.org/license",
            "mit OR apache-2.0",
            "[mit, apache-2.0]",
            "{name: mit}",
            "../LICENSE",
            "mit/apache-2.0",
            "true",
        ):
            with self.subTest(value=value):
                self.assert_rejected_or_unknown(
                    {"README.md": card_bytes(f"license: {value}")}, "license"
                )

    def test_duplicate_front_matter_fields_are_ambiguous(self):
        cases = (
            ("license: mit\nlicense: apache-2.0", "license"),
            ("base_model: first/model\nbase_model: second/model", "parents"),
            (
                "base_model:\n  - first/model\nbase_model: second/model",
                "parents",
            ),
            (
                "base_model: upstream/model\n"
                "base_model_relation: merge\n"
                "base_model_relation: finetune",
                "relation",
            ),
        )
        for front_matter, field in cases:
            with self.subTest(front_matter=front_matter):
                self.assert_rejected_or_unknown(
                    {"README.md": card_bytes(front_matter)}, field
                )

    def test_malformed_or_unterminated_front_matter(self):
        for raw in (
            b"---\nlicense: mit\nbase_model: wrong/model\n",
            b"---\nlicense: mit\nbase_model: wrong/model\n--\n",
            b"---\nlicense: mit\nbase_model: wrong/model\n---missing\n",
            b"---\nlicense: \xff\nbase_model: \xff\n---\n",
        ):
            with self.subTest(raw=raw):
                self.assert_rejected_or_unknown(
                    {"README.md": raw}, "license", "parents", "relation"
                )

    def test_results_do_not_leak_between_calls(self):
        populated = {
            "config.json": config_bytes(
                {
                    "model_type": "example",
                    "max_position_embeddings": 1024,
                    "vision_config": {"image_size": 224},
                }
            ),
            "README.md": card_bytes(
                "license: mit\nbase_model: upstream/model\n"
                "base_model_relation: finetune"
            ),
        }
        first = self.extract_files(populated)
        empty = self.extract_files({})
        self.assert_unknown(
            empty,
            "architecture",
            "context",
            "context_source",
            "modality_signals",
            "license",
            "parents",
            "relation",
        )
        self.assertEqual(first, self.extract_files(populated))


if __name__ == "__main__":
    unittest.main()
