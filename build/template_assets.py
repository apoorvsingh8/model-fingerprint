"""Load pinned tokenizer and chat-template assets from a trusted local cache.

Pins verify file contents. They do not make templates safe to execute or
authenticate the manifest. The caller must trust the manifest, cache, and
templates. The revision identifies the caller's snapshot. File digests bind
the assets to that snapshot.

This loader performs no network access and loads no remote code or models.
Rendering targets the transformers 5.27.1 chat-template API. Other versions
may differ. Model-specific and multimodal processors are unsupported.
Local rendering and tokenization do not guarantee serving equivalence.
"""

import hashlib
import json
import os
import re
import stat
from contextlib import ExitStack
from pathlib import Path


_CONFIG = "tokenizer_config.json"
_TOKENIZER = "tokenizer.json"
_COMPAT = "tokenizer-compat/tokenizer.json"
_TEMPLATE = "chat_template.jinja"
_COMPAT_TEMPLATE = "tokenizer-compat/chat_template.jinja"
_ALLOWED = frozenset({_CONFIG, _TOKENIZER, _COMPAT, _TEMPLATE, _COMPAT_TEMPLATE})
_REPO = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]*/[A-Za-z0-9_-][A-Za-z0-9._-]*")


def _manifest(source):
    if type(source) is not dict or source.keys() != {"repo", "revision", "files"}:
        raise ValueError("Invalid asset manifest")
    repo = source["repo"]
    revision = source["revision"]
    if type(repo) is not str or not _REPO.fullmatch(repo):
        raise ValueError("Invalid repository")
    if type(revision) is not str or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Invalid revision")
    if type(source["files"]) is not dict:
        raise ValueError("Invalid file pins")
    pins = source["files"].copy()
    if (
        not pins.keys() <= _ALLOWED
        or (_COMPAT_TEMPLATE in pins and (_COMPAT not in pins or _TEMPLATE in pins or _TOKENIZER in pins))
        or _CONFIG not in pins
        or not ({_TOKENIZER, _COMPAT} & pins.keys())
    ):
        raise ValueError("Unsupported or missing assets")
    for name, digest in pins.items():
        if type(name) is not str or type(digest) is not str:
            raise ValueError("Invalid file pin")
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("Invalid file pin")
    return repo, pins


def _read_assets(cache, repo, pins):
    directory = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    regular = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    assets = {}
    with ExitStack() as stack:
        parent = os.open(cache, directory)
        stack.callback(os.close, parent)
        for part in repo.split("/"):
            parent = os.open(part, directory, dir_fd=parent)
            stack.callback(os.close, parent)
        for name, digest in pins.items():
            folder = parent
            parts = name.split("/")
            for part in parts[:-1]:
                folder = os.open(part, directory, dir_fd=folder)
                stack.callback(os.close, folder)
            fd = os.open(parts[-1], regular, dir_fd=folder)
            stack.callback(os.close, fd)
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError("Invalid asset type")
            with open(fd, "rb", closefd=False) as stream:
                data = stream.read()
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError("Asset digest mismatch")
            assets[name] = data.decode("utf-8")
    return assets


def _config_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate configuration key")
        result[key] = value
    return result


def _template(assets, config):
    if _TEMPLATE in assets or _COMPAT_TEMPLATE in assets:
        value = assets[_TEMPLATE if _TEMPLATE in assets else _COMPAT_TEMPLATE]
    else:
        value = config.get("chat_template")
        if isinstance(value, list):
            named = {}
            for entry in value:
                if not isinstance(entry, dict) or entry.keys() != {"name", "template"}:
                    raise ValueError("Invalid named template")
                name = entry["name"]
                if not isinstance(name, str) or name in named:
                    raise ValueError("Invalid template name")
                named[name] = entry["template"]
            value = named
        if isinstance(value, dict):
            if not all(isinstance(item, str) for item in value.values()):
                raise ValueError("Invalid named template")
            value = value.get("default")
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Missing or invalid template")
    return value


def load(source, cache: Path):
    """Return keyword-only render and plain-text encode callables."""
    repo, pins = _manifest(source)
    try:
        assets = _read_assets(cache, repo, pins)
        config = json.loads(assets[_CONFIG], object_pairs_hook=_config_object)
        if not isinstance(config, dict):
            raise ValueError("Invalid tokenizer configuration")
        template = _template(assets, config)
        tokens = {}
        for key in ("bos_token", "eos_token", "unk_token", "pad_token"):
            value = config.get(key)
            if value is None:
                continue
            if isinstance(value, dict):
                value = value.get("content")
            if not isinstance(value, str):
                raise ValueError("Invalid special token")
            tokens[key] = value

        from tokenizers import Tokenizer
        from transformers.utils.chat_template_utils import render_jinja_template

        tokenizer = Tokenizer.from_str(assets[_TOKENIZER if _TOKENIZER in pins else _COMPAT])
        tokenizer.no_truncation()
        tokenizer.no_padding()
    except Exception:
        raise ValueError("Unable to load pinned assets") from None

    def render(*, messages, tools, add_generation_prompt, continue_final_message):
        if type(add_generation_prompt) is not bool or type(continue_final_message) is not bool:
            raise ValueError("Invalid rendering flags")
        try:
            rendered, _ = render_jinja_template(
                conversations=[messages],
                tools=tools,
                chat_template=template,
                add_generation_prompt=add_generation_prompt,
                continue_final_message=continue_final_message,
                **tokens,
            )
            if not isinstance(rendered, list) or len(rendered) != 1:
                raise ValueError("Unexpected renderer output")
            if not isinstance(rendered[0], str):
                raise ValueError("Invalid rendered value")
            return rendered[0]
        except Exception:
            raise ValueError("Template rendering failed") from None

    def encode(text):
        if not isinstance(text, str):
            raise ValueError("Expected text")
        try:
            return tokenizer.encode(text, add_special_tokens=False).ids
        except Exception:
            raise ValueError("Tokenization failed") from None

    return render, encode
