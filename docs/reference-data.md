# Model Fingerprint reference data

Model Fingerprint groups tokenizers by their measured token counts on a shared pool of probe strings. Contributors can use the reference data to inspect which models share a fingerprint, trace the tokenizer files behind each measurement, and rebuild the probe sets.

The reference contains 42 sources, 27 groups, 120 probes, and 50 sets of 12 probes each.

## Rebuild the reference

Use a clean checkout and a virtual environment. Keep Python assertions enabled for the file hash checks. The builder imports the set selector as its last step. Running it again in a separate process is unnecessary.

Run these commands from the repository root with Python and `curl` available.

```sh
python -m pip install -r requirements.txt
python build/build_reference.py
```

[requirements.txt](../requirements.txt) pins the Python dependencies. [build_reference.py](../build/build_reference.py) loads the source manifest, verifies tokenizer files, measures the probe pool, and writes the intermediate groups. It also imports [select_sets.py](../build/select_sets.py), which generates the reference.

To change the source list, edit [build/models.txt](../build/models.txt) and run the downloader before rebuilding.

```sh
python build/download.py
python build/build_reference.py
```

Review changes to both [data/sources.json](../data/sources.json) and [data/reference.json](../data/reference.json). The selector prints the reference version and the counts of groups, models, probes, and sets.

## Source selection and pinning

[download.py](../build/download.py) reads whitespace-separated repository identifiers from [build/models.txt](../build/models.txt). It retrieves each repository's Hugging Face metadata, records the commit SHA from `sha`, and checks the repository file listing against a fixed list of supported assets.

| Asset | Selection rule |
| --- | --- |
| `tokenizer.json` | Include when present |
| `tokenizer_config.json` | Include when present |
| `tokenizer.model` | Include when present unless the root `tokenizer.json` was selected |
| `tiktoken.model` | Include when present |
| `tokenizer-compat/tokenizer.json` | Include when present |
| `tokenization_kimi.py` | Include when present |
| `tokenization_chatglm.py` | Include when present |
| `chat_template.jinja` | Include when present |
| `tokenizer-compat/chat_template.jinja` | Include when present |

The downloader requests files at the recorded commit and calculates a SHA-256 digest of each file's raw bytes. A repository contributes a manifest entry only when the downloader returns at least one file. Exceptions are printed, and failed entries are omitted. Check the resulting manifest for missing repositories when changing the source list.

[build_reference.py](../build/build_reference.py) runs the downloader automatically if [data/sources.json](../data/sources.json) is absent. An existing manifest supplies the repository identifiers, pinned revisions, and expected file hashes. Editing the model list alone leaves that manifest unchanged.

## Cache and hash verification

[download.py](../build/download.py) stores metadata and assets under `build/cache/<repo>/`. Metadata uses the filename `meta`, and assets retain their repository-relative filenames. A cache miss downloads to a temporary file and moves it into place after the download succeeds. A cache hit reads the existing bytes directly.

The cache key contains the repository and filename but omits the revision. Running the downloader again can therefore reuse older metadata or assets. To refresh a repository from upstream, remove its cached metadata and assets together before regenerating the manifest.

For every manifest entry, [build_reference.py](../build/build_reference.py) fetches missing files at the pinned revision and asserts that each file's SHA-256 digest matches the manifest. This check also covers cached files and chat templates. If a cached file fails verification, remove that file and rebuild against the existing manifest to fetch the pinned copy again.

## Encoding modes

[build_reference.py](../build/build_reference.py) chooses an encoder for each source and records its vocabulary size alongside the repository identifier.

| Mode | Selection | Token count | Vocabulary size |
| --- | --- | --- | --- |
| Hugging Face Tokenizers | First manifest filename ending in `tokenizer.json` | Length of the encoded ID sequence with padding, truncation, and automatic special-token insertion disabled | `get_vocab_size()` |
| SentencePiece | No tokenizer JSON and the repository identifier starts with `internlm` | Length of `encode(s)` using `tokenizer.model` | `len(t)` |
| tiktoken | Remaining sources | Length of `encode_ordinary(s)` with an empty special-token mapping | Number of mergeable ranks |

The tiktoken loader parses the first matching Python file with `ast` to extract `pat_str`. It reads the first matching model file as base64-encoded token bytes paired with integer ranks.

### Structural digest

The builder adds a `structure` digest to each source entry. Its inputs depend on the encoding mode.

- For tokenizer JSON, the builder takes `normalizer`, `pre_tokenizer`, `model`, and `added_tokens` in that order. Missing fields become JSON `null`. It serializes the list with sorted object keys and hashes the encoded JSON with SHA-256.
- For the other modes, the builder excludes filenames ending in `.jinja` from the file-to-hash mapping, serializes the remaining mapping with sorted keys, and hashes the encoded JSON with SHA-256.

The structural digest describes selected tokenizer assets. Group membership depends on measured probe values.

## Probe measurements and grouping

[build_reference.py](../build/build_reference.py) imports the probe pool and its surrounding strings from [probes.py](../build/probes.py). For each tokenizer, it calculates a baseline and one signed token-count difference per probe.

```python
base = count(prefix + suffix)
value = count(prefix + probe + suffix) - base
```

For example, if the surrounding strings together encode to 8 tokens and inserting a probe produces 11 tokens, the stored value is `3`. The calculation includes any changes in tokenization where the probe meets the surrounding strings.

The builder groups sources whose complete value arrays match exactly. It gives each new group the final component of its first repository identifier and writes the groups to `build/cache/groups.json`.

[select_sets.py](../build/select_sets.py) then performs a second grouping pass.

1. Check that the intermediate group count matches the 30 entries in the display-name list.
2. Assign display names in intermediate group order.
3. Remove the final five values from each group to exclude reserved markers.
4. Merge groups whose remaining arrays match, retaining the first group's display name and combining their model lists.

This produces the 27 reference groups. When changing source order or membership, review the positional display-name mapping. The count assertion alone cannot detect a reordered list of groups.

## Probe and set selection

[select_sets.py](../build/select_sets.py) compares every pair of groups. Each candidate probe defines a column of values across the groups. A probe distinguishes a pair when the two groups have different values in that column.

For each pair, the selector counts how many candidate probes distinguish it. It prints pairs with fewer than five distinguishing probes and asserts that every pair has at least three.

The selector ranks probes by summing `1 / frequency**3` over the pairs they distinguish. This gives greater weight to pairs that few probes distinguish. It skips probes that distinguish no pairs and columns identical to an already retained column, stopping at 120 probes.

To construct each set, the selector starts with a requirement of three distinctions per group pair. It chooses 12 different probes using randomized scores that favor pairs whose requirement remains unmet, with extra weight for rare distinctions. It accepts a set only if every pair differs on at least three selected probes and the combination has not already been accepted.

The selector makes up to 500 attempts and asserts that it collected 50 distinct sets. It then remaps the selected probe indices into the retained 120-probe array.

## Source manifest schema

[data/sources.json](../data/sources.json) is an array of objects. [download.py](../build/download.py) writes the first three fields, and [build_reference.py](../build/build_reference.py) adds `structure` when it rewrites the manifest.

| Field | JSON type | Meaning |
| --- | --- | --- |
| `repo` | string | Hugging Face repository identifier |
| `revision` | string | Commit SHA recorded from repository metadata |
| `files` | object | Repository-relative filenames mapped to hexadecimal SHA-256 digests of raw file bytes |
| `structure` | string | Hexadecimal SHA-256 digest of the selected structural inputs |

The `files` hashes verify individual assets. The `structure` field summarizes the inputs described under [Structural digest](#structural-digest).

## Reference schema

[data/reference.json](../data/reference.json) is an object written by [select_sets.py](../build/select_sets.py).

| Field | JSON type | Meaning |
| --- | --- | --- |
| `prefix` | string | Text placed before each probe |
| `suffix` | string | Text placed after each probe |
| `groups` | array of objects | The 27 groups after reserved-marker removal and merging |
| `probes` | array of strings | The 120 retained probes in reference order |
| `sets` | array of integer arrays | The 50 sets, each containing 12 zero-based indices into `probes` |
| `version` | string | First 10 hexadecimal characters of the reference content digest |

Each entry in `groups` has the following fields.

| Field | JSON type | Meaning |
| --- | --- | --- |
| `name` | string | Display name assigned during selection |
| `models` | array of objects | Sources sharing the group's measured values |
| `models[].repo` | string | Repository identifier corresponding to a source manifest entry |
| `models[].vocab` | integer | Vocabulary size reported by the selected encoder |
| `values` | array of integers | Token-count differences aligned with the 120 entries in `probes` |

For example, `sets[0][0]` gives the probe index for the first entry of the first set. Use that same index to retrieve the probe text and each group's expected value.

```python
i = reference["sets"][0][0]
probe = reference["probes"][i]
text = reference["prefix"] + probe + reference["suffix"]
expected = reference["groups"][0]["values"][i]
```

`expected` is the difference from the baseline for the first group. To compare a measured count with it, subtract the count of `prefix + suffix` from the count of `text`.

## Version semantics

[select_sets.py](../build/select_sets.py) constructs the reference fields in the order `prefix`, `suffix`, `groups`, `probes`, and `sets`. Before adding `version`, it computes the identifier with Python's default JSON serialization.

```python
version = hashlib.sha256(json.dumps(ref).encode()).hexdigest()[:10]
```

The final file uses compact JSON with `ensure_ascii=False` and includes `version`. Hashing the final file bytes therefore produces a different digest input.

To recompute the identifier from a loaded reference, preserve object key order and remove `version` before serializing.

```python
import hashlib
import json
from pathlib import Path

reference = json.loads(Path("data/reference.json").read_text(encoding="utf-8"))
payload = reference.copy()
recorded = payload.pop("version")
computed = hashlib.sha256(json.dumps(payload).encode()).hexdigest()[:10]
assert computed == recorded
```

The identifier covers the serialized reference content, including group order, model membership, probe order, and set order. Source revisions and file hashes live in the separate manifest. A change confined to those manifest fields leaves the reference version unchanged.
