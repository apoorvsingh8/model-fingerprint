#!/usr/bin/env python3
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import tokenizers

ROOT = Path.cwd()
PROBES = ("<|start|>", "<|audio|>", "<|fim_prefix|>")
MARKERS = {
    "Glimmer": "meta-models/Muse-Glimmer-1.5-30B",
    "Spark": "mlx-community/Muse-Spark-Open-816B-A42B-oQ3e",
    "Scout": "unsloth/Llama-4-Scout-17B-16E-Instruct",
}
LINK = re.compile(
    r"\[([^\]]+)\]\(https://huggingface\.co/"
    r"([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)"
    r"(?:/tree/([0-9a-fA-F]{7,64}))?/?\)"
)
errors = []


def fail(message):
    errors.append(message)
    print(f"FAIL {message}", file=sys.stderr)


def check(actual, expected, context):
    if actual != expected:
        fail(f"{context}: expected {expected!r}, got {actual!r}")


def read_json(path):
    return json.loads(path.read_bytes())


def digest(data):
    return hashlib.sha256(data).hexdigest()


def field_hash(obj, key):
    if key not in obj:
        return "unknown"
    return digest(json.dumps(obj[key], sort_keys=True).encode())[:12]


def unquote(cell):
    cell = cell.strip()
    if len(cell) >= 2 and cell.startswith("`") and cell.endswith("`"):
        return cell[1:-1].strip()
    return cell


def table_rows(markdown):
    fence = None
    for number, line in enumerate(markdown.splitlines(), 1):
        line = line.strip()
        if fence is not None:
            if re.fullmatch(re.escape(fence[0]) + "{" + str(len(fence)) + r",}\s*", line):
                fence = None
            continue
        opening = re.match(r"(`{3,}|~{3,})", line)
        if opening:
            fence = opening.group(1)
            continue
        if "|" not in line:
            continue
        if line.startswith("|"):
            line = line[1:]
        if line.endswith("|") and not line.endswith(r"\|"):
            line = line[:-1]
        cells = [part.strip() for part in re.split(r"(?<!\\)\|", line)]
        if len(cells) > 1:
            yield number, cells


def parse_tables(markdown):
    inventory = defaultdict(list)
    markers = defaultdict(list)
    for number, cells in table_rows(markdown):
        first = unquote(cells[0])
        if first in MARKERS:
            markers[first].append((number, cells))
            continue
        match = LINK.fullmatch(first)
        if match is None:
            if len(cells) == 6 and (
                "huggingface.co/" in first
                or re.fullmatch(r"[0-9a-fA-F]{12}", unquote(cells[1]))
            ):
                fail(f"line {number}: invalid inventory link {first!r}")
            continue
        _, repo, tree = match.groups()
        if len(cells) != 6:
            if len(cells) > 1 and re.fullmatch(
                r"[0-9a-fA-F]{12}", unquote(cells[1])
            ):
                fail(f"line {number}: expected six inventory columns")
            continue
        inventory[repo].append((number, tree, [unquote(c) for c in cells]))
    return inventory, markers


def inspect_tokenizer(repo, source, row, marker_name, marker_rows, reference):
    files = source["files"]
    path = ROOT / "build" / "cache" / repo / "tokenizer.json"
    checksum = files.get("tokenizer.json")
    if "tokenizer.json" not in files:
        if path.exists():
            fail(f"{repo}: cached tokenizer.json is absent from source manifest")
            return False
        encoder_files = [
            name for name in files
            if Path(name).name in {
                "tokenizer.model", "tokenization_chatglm.py",
                "encoder.json", "vocab.json", "spiece.model",
                "sentencepiece.bpe.model", "tokenizer.tiktoken",
            }
            or name.endswith((".tiktoken", ".model"))
        ]
        if not encoder_files:
            fail(f"{repo}: no tokenizer.json or identifiable encoder artifact")
            return False
        if row is not None:
            check(row[3:6], ["unknown"] * 3, f"{repo} encoder-only fields")
        if marker_name is not None:
            fail(f"{repo}: tokenizer.json required for marker validation")
            return False
        print(f"SKIP {repo}: encoder-only, no tokenizer.json ({', '.join(encoder_files)})")
        return False

    if not isinstance(checksum, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", checksum):
        fail(f"{repo}: invalid tokenizer.json SHA-256 in source manifest")
        return False
    if not path.is_file():
        fail(f"{repo}: missing declared cache file {path}")
        return False

    raw = path.read_bytes()
    actual_checksum = digest(raw)
    check(actual_checksum, checksum.lower(), f"{repo} tokenizer.json SHA-256")
    obj = json.loads(raw)
    if not isinstance(obj, dict):
        fail(f"{repo}: tokenizer.json must be an object")
        return False

    count = "unknown"
    if "added_tokens" in obj:
        if not isinstance(obj["added_tokens"], list):
            fail(f"{repo}: added_tokens must be an array when present")
        else:
            count = str(len(obj["added_tokens"]))
    if row is not None:
        check(row[3], count, f"{repo} added_tokens count")
        for index, key in ((4, "added_tokens"), (5, "post_processor")):
            check(row[index], field_hash(obj, key), f"{repo} {key} SHA-256 prefix")

    if marker_name is not None:
        tokenizer = tokenizers.Tokenizer.from_str(raw.decode("utf-8"))
        prefix, suffix = reference["prefix"], reference["suffix"]

        def length(probe):
            return len(tokenizer.encode(
                prefix + probe + suffix, add_special_tokens=False
            ).ids)

        baseline = length("")
        deltas = [length(probe) - baseline for probe in PROBES]
        for number, cells in marker_rows:
            if len(cells) != 4:
                fail(f"line {number}: expected marker name and three deltas")
                continue
            for probe, cell, delta in zip(PROBES, cells[1:], deltas):
                value = unquote(cell)
                if not re.fullmatch(r"[+-]?[0-9]+", value):
                    fail(f"line {number}: invalid delta {value!r} for {probe}")
                    continue
                check(int(value), delta, f"line {number} {marker_name} {probe}")
        print(f"MARKERS {marker_name} baseline={baseline} deltas={deltas}")
    return True


def main():
    if tokenizers.__version__ != "0.22.2":
        fail(f"expected tokenizers 0.22.2, found {tokenizers.__version__}")
        return 1

    sources = read_json(ROOT / "data" / "sources.json")
    reference = read_json(ROOT / "data" / "reference.json")
    markdown = (ROOT / "research" / "tokenizers.md").read_text(encoding="utf-8")
    if not isinstance(sources, list):
        raise ValueError("sources.json must contain an array")
    if not all(isinstance(reference[k], str) for k in ("prefix", "suffix")):
        raise ValueError("reference prefix and suffix must be strings")

    by_repo = {}
    for source in sources:
        repo = source["repo"]
        if repo in by_repo:
            fail(f"duplicate source entry for {repo}")
        by_repo[repo] = source

    members = Counter()
    for group in reference["groups"]:
        models = group["models"]
        if not isinstance(models, list):
            raise ValueError("group models must be an array")
        if len(models) > 1:
            members.update(model["repo"] for model in models)
    if not members:
        fail("no members of multi-model groups found")
    for repo, occurrences in members.items():
        if occurrences != 1:
            fail(f"{repo}: appears {occurrences} times in multi-model groups")

    inventory, markers = parse_tables(markdown)
    for repo in sorted(set(inventory) - set(members)):
        fail(f"unexpected inventory repo {repo} at lines {[r[0] for r in inventory[repo]]}")
    for repo in sorted(members):
        check(len(inventory[repo]), 1, f"{repo} inventory row count")
    for name in MARKERS:
        check(len(markers[name]), 1, f"{name} marker row count")

    marker_by_repo = {repo: name for name, repo in MARKERS.items()}
    verified = 0
    for repo in sorted(set(members) | set(marker_by_repo)):
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo) or any(
            part in {".", ".."} for part in repo.split("/")
        ):
            fail(f"invalid repository identifier {repo!r}")
            continue
        source = by_repo.get(repo)
        if source is None:
            fail(f"{repo}: missing source entry")
            continue
        revision = source["revision"]
        if not isinstance(revision, str) or not re.fullmatch(
            r"[0-9a-fA-F]{12,64}", revision
        ):
            fail(f"{repo}: invalid source revision {revision!r}")
            continue
        revision = revision.lower()
        rows = inventory.get(repo, [])
        for number, tree, cells in rows:
            check(cells[1], revision[:12], f"line {number} {repo} revision prefix")
            if tree is not None and not revision.startswith(tree.lower()):
                fail(f"line {number}: {repo} tree revision {tree} differs from {revision}")
        name = marker_by_repo.get(repo)
        try:
            if inspect_tokenizer(
                repo, source, rows[0][2] if rows else None,
                name, markers.get(name, []), reference,
            ):
                verified += 1
        except Exception as exc:
            fail(f"{repo}: {type(exc).__name__}: {exc}")

    print(
        f"Inventory members={len(members)} "
        f"rows={sum(map(len, inventory.values()))} "
        f"tokenizer files checked={verified} failures={len(errors)}"
    )
    return int(bool(errors))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"FAIL {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
