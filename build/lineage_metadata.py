"""Extract declared metadata offline. Claims do not establish license approval or ancestry."""

import hashlib
import json
import re
from collections.abc import Mapping

_LIMIT = 2 * 1024 * 1024
_FILES = {"config.json", "README.md", "LICENSE"}
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}")
_FIELD = re.compile(r"([A-Za-z_][A-Za-z0-9_-]*):(?: +(.+))?")
_ITEM = re.compile(r"( *)- +(.+)")
_RELATIONS = {"adapter", "finetune", "merge", "quantized"}
_YAML_NONSTRING = {"true", "false", "null", "yes", "no", "on", "off"}


def _repo_name(value):
    parts = value.split("/")
    return len(parts) == 2 and all(
        _ID.fullmatch(part)
        and not part.endswith((".", "-"))
        and ".." not in part
        and "--" not in part
        for part in parts
    ) and not value.endswith(".git")


def _unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate config key")
        obj[key] = value
    return obj


def _invalid_constant(_):
    raise ValueError("invalid JSON constant")


def _literal(text):
    if len(text) > 195:
        return ""
    if len(text) >= 2 and text[0] in "\"'" and text[-1] == text[0]:
        return text[1:-1]
    if text.lower() in _YAML_NONSTRING or re.fullmatch(
        r"[0-9][0-9_.:+-]*(?:[eE][-+]?[0-9]+)?|0[xXbBoO][0-9a-fA-F_]+", text
    ):
        return ""
    return text


def _card_fields(card):
    lines = card.removeprefix("\ufeff").replace("\r\n", "\n").split("\n")
    fields = {}
    if lines[0] != "---":
        return fields
    current = None
    for line in lines[1:]:
        if line == "---":
            return fields
        if re.search(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u2028\u2029]", line):
            return {}
        line = line.rstrip(" ")
        if not line or line.lstrip(" ").startswith("#"):
            continue
        field = _FIELD.fullmatch(line)
        if field:
            current, value = field.groups()
            if current in fields:
                return {}
            fields[current] = (value or "", [])
        elif current and (line.startswith(" ") or _ITEM.fullmatch(line)):
            fields[current][1].append(line)
        else:
            return {}
    return {}


def _scalar(fields, key):
    value, continuation = fields.get(key, ("", []))
    return "" if continuation else _literal(value)


def _parents(fields):
    value, lines = fields.get("base_model", ("", []))
    if value:
        name = _literal(value)
        return [name] if not lines and _repo_name(name) else []
    names = []
    indent = None
    for line in lines:
        match = _ITEM.fullmatch(line)
        if not match:
            return []
        spaces, value = match.groups()
        if indent is not None and spaces != indent:
            return []
        indent = spaces
        name = _literal(value)
        if not _repo_name(name):
            return []
        names.append(name)
    return names


def extract(repo, revision, files):
    """Return JSON-compatible metadata from supplied UTF-8 byte strings."""
    if not isinstance(repo, str) or not isinstance(revision, str):
        raise TypeError("repo and revision must be strings")
    if not _repo_name(repo) or not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise ValueError("invalid repository or revision")
    if not isinstance(files, Mapping):
        raise TypeError("files must be a mapping")

    sources = {}
    documents = {}
    for name, data in files.items():
        if name not in _FILES:
            raise ValueError("unexpected source filename")
        if not isinstance(data, bytes):
            raise TypeError("source content must be bytes")
        if len(data) > _LIMIT:
            raise ValueError("source exceeds size limit")
        documents[name] = data.decode("utf-8", errors="strict")
        sources[name] = hashlib.sha256(data).hexdigest()

    config = json.loads(
        documents.get("config.json", "{}"),
        object_pairs_hook=_unique_object,
        parse_constant=_invalid_constant,
    )
    if not isinstance(config, dict):
        raise ValueError("config must be a JSON object")

    architecture = config.get("model_type")
    if not isinstance(architecture, str) or not _ID.fullmatch(architecture):
        architecture = None

    context = context_source = None
    for section, path in (
        (config.get("text_config"), "text_config.max_position_embeddings"),
        (config, "max_position_embeddings"),
    ):
        if isinstance(section, dict):
            value = section.get("max_position_embeddings")
            if type(value) is int and 0 < value <= 2**53 - 1:
                context, context_source = value, path
                break

    if context is None and architecture == "chatglm":
        length = config.get("seq_length")
        if type(length) is int and 0 < length <= 2**53 - 1:
            context, context_source = length, "seq_length"

    fields = _card_fields(documents.get("README.md", ""))
    license_id = _scalar(fields, "license")
    relation = _scalar(fields, "base_model_relation")
    return {
        "repo": repo,
        "revision": revision,
        "sources": sources,
        "architecture": architecture,
        "context": context,
        "context_source": context_source,
        "modality_signals": [
            key for key in ("vision_config", "audio_config", "text_config")
            if isinstance(config.get(key), dict) and config[key]
        ],
        "license": license_id if _ID.fullmatch(license_id) else None,
        "parents": _parents(fields),
        "relation": relation if relation in _RELATIONS else None,
    }
