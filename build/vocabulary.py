"""Compare literal vocabulary strings. Shared/union gives their Jaccard ratio.
Encoding conventions are preserved. These counts do not establish lineage.
"""

import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path


CACHE = Path("build/cache")
FILES = ("tokenizer.json", "tokenizer-compat/tokenizer.json")


def verified_json(repo, filename, digest):
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
        raise ValueError(f"Invalid SHA-256 for {repo}/{filename}")
    path = (CACHE / repo / filename).resolve()
    path.relative_to(CACHE.resolve())
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest.lower():
        raise ValueError(f"SHA-256 mismatch for {repo}/{filename}")
    return json.loads(data.decode("utf-8"))


def parse_tokenizer(document):
    if not isinstance(document, dict):
        return None
    model = document.get("model")
    if not isinstance(model, dict):
        return None

    raw = model.get("vocab")
    added_rows = document.get("added_tokens", [])
    kind = model.get("type")
    vocab = {}
    if isinstance(raw, dict):
        for token, token_id in raw.items():
            if not isinstance(token, str) or type(token_id) is not int or token_id < 0:
                return None
            vocab[sys.intern(token)] = token_id
    elif isinstance(raw, list):
        for token_id, row in enumerate(raw):
            if not (
                isinstance(row, list)
                and len(row) == 2
                and isinstance(row[0], str)
                and type(row[1]) in (float, int)
            ):
                return None
            token = sys.intern(row[0])
            if token in vocab:
                return None
            vocab[token] = token_id
    else:
        return None
    del raw
    if not isinstance(kind, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", kind) or not isinstance(added_rows, list):
        return None
    added = set()
    for row in added_rows:
        if not (
            isinstance(row, dict)
            and isinstance(row.get("content"), str)
            and type(row.get("id")) is int
            and row["id"] >= 0
            and type(row.get("special")) is bool
        ):
            return None
        added.add(sys.intern(row["content"]))
    return vocab, added, kind


def compare(left, right):
    a, added_a, _ = left
    b, added_b, _ = right
    if len(a) > len(b):
        a, b = b, a
    shared = same_id = 0
    for token, token_id in a.items():
        other_id = b.get(token)
        if other_id is not None:
            shared += 1
            same_id += token_id == other_id
    if len(added_a) > len(added_b):
        added_a, added_b = added_b, added_a
    added_shared = sum(token in added_b for token in added_a)
    return shared, len(a) + len(b) - shared, same_id, added_shared


def main():
    manifest = json.loads(Path("data/sources.json").read_text(encoding="utf-8"))
    if not isinstance(manifest, list):
        raise ValueError("Expected a list of sources")

    sources = []
    parsed = []
    for source in manifest:
        repo = source["repo"]
        if not isinstance(repo, str) or any(
            part in ("", ".", "..") for part in repo.split("/")
        ):
            raise ValueError("Invalid repository path")
        files = source["files"]
        if not isinstance(files, dict):
            raise ValueError(f"Invalid file manifest for {repo}")
        entry = None
        for filename in FILES:
            if filename in files:
                document = verified_json(repo, filename, files[filename])
                if entry is None:
                    entry = parse_tokenizer(document)
                del document
        parsed.append(entry)
        sources.append(
            None if entry is None else {
                "repo": repo,
                "size": len(entry[0]),
                "added": len(entry[1]),
                "kind": entry[2],
            }
        )

    pairs = [
        [i, j, *compare(left, parsed[j])]
        for i, left in enumerate(parsed) if left is not None
        for j in range(i + 1, len(parsed)) if parsed[j] is not None
    ]
    output = Path("site/vocabulary.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=output.parent, delete=False
    ) as temp:
        path = Path(temp.name)
        try:
            json.dump({"sources": sources, "pairs": pairs}, temp, separators=(",", ":"))
            temp.write("\n")
            temp.close()
            os.chmod(path, 0o644)
            os.replace(path, output)
        finally:
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
