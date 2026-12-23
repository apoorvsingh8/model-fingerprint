# Adding models to Model Fingerprint

Use this checklist to add a tokenizer reference, determine whether it belongs to an existing group, and verify the resulting catalog.

The current inventory contains **42 sources, 27 reference groups, and 50 probe sets**. The build uses 30 intermediate group names before merging groups that differ only on reserved markers. Keep these counts separate when reviewing changes.

## How grouping works

[build/build_reference.py](../build/build_reference.py) measures each tokenizer against the probe pool defined in [build/probes.py](../build/probes.py). For each probe, it calculates the change in token count relative to the empty wrapper.

```python
base = count(prefix + suffix)
delta = count(prefix + probe + suffix) - base
```

Two sources enter the same intermediate group when their complete lists of deltas match. Vocabulary size and structural hashes are recorded separately. Neither determines group membership.

[build/select_sets.py](../build/select_sets.py) assigns display names to intermediate groups, removes the final five reserved markers from their measurements, and merges groups whose remaining values match. The first group in each merge retains its display name.

A new source can therefore have three outcomes.

| Measurement result | Required change |
| --- | --- |
| Matches an existing intermediate group | Review the existing display name and membership. |
| Creates an intermediate group that merges after marker removal | Add an intermediate name and review the surviving display name. |
| Remains distinct after marker removal | Add an intermediate name and verify the new reference group passes probe selection. |

## Contributor checklist

### 1. Establish a baseline

- [ ] Work in an isolated checkout with a separate build cache.
- [ ] Preserve the current [source manifest](../data/sources.json) and [reference catalog](../data/reference.json) for comparison.
- [ ] Record the existing source order, group memberships, display names, inventory counts, and reference version.
- [ ] Review the upstream repository's terms before downloading files. Check [THIRD-PARTY-NOTICES.md](../THIRD-PARTY-NOTICES.md) for the project's redistribution boundaries.

### 2. Add the upstream repository

- [ ] Append the repository identifier to [build/models.txt](../build/models.txt). Use the upstream `owner/repository` spelling, as in `Qwen/Qwen3-8B`.
- [ ] Check that the identifier is unique.
- [ ] Confirm that [build/download.py](../build/download.py) recognizes the required tokenizer files and that [build/build_reference.py](../build/build_reference.py) can load them.

Appending a source preserves the encounter order of existing sources. Inserting one earlier can change the order in which intermediate groups are created.

The reference loader supports three paths.

| Source assets | Loading behavior |
| --- | --- |
| A file ending in `tokenizer.json` | Loads the first matching file with `tokenizers`, disables padding and truncation, and encodes without added special tokens. |
| A repository beginning with `internlm` without a matching JSON tokenizer | Loads `tokenizer.model` with SentencePiece. |
| Other sources without a matching JSON tokenizer | Extracts `pat_str` from Python source and reads mergeable ranks from a model file for `tiktoken`. |

The downloader skips `tokenizer.model` when it has already collected the top-level `tokenizer.json`. Check the available files carefully if the repository uses a compatibility tokenizer or a different file layout.

If the source requires another format, extend and test the downloader and loader before including it in the catalog.

### 3. Pin the source and verify its hashes

- [ ] Run the downloader in the isolated checkout.

```sh
python build/download.py
```

- [ ] Compare the generated [source manifest](../data/sources.json) with the baseline.
- [ ] Verify that the new entry contains the intended repository identifier, resolved revision, and SHA-256 digest for every collected file.
- [ ] Preserve existing revision and file pins unless an upstream refresh is an intentional part of the change.
- [ ] Check for missing repositories and unexpected file changes before continuing.

[build/download.py](../build/download.py) rewrites the manifest from successful downloads. It catches repository-level exceptions and filters out empty results. A completed downloader run alone does not establish that every requested source was included.

The downloader also reuses cached metadata and files when they exist. An isolated cache helps avoid carrying stale files into a new measurement. A fresh download can resolve newer revisions for existing repositories, so review the diff and retain the original pins for unrelated sources.

The reference builder only invokes the downloader automatically when the manifest is absent. Editing `build/models.txt` alone leaves an existing manifest unchanged.

### 4. Measure the tokenizer and check group ordering

- [ ] Run the reference builder with the reviewed manifest.

```sh
python build/build_reference.py
```

- [ ] Check that the builder verifies the recorded file hashes.
- [ ] Inspect the intermediate memberships in `build/cache/groups.json`.
- [ ] Compare each intermediate group's position and member repositories with the hardcoded `names` list in [build/select_sets.py](../build/select_sets.py).

The builder writes intermediate groups before importing the selection script. If the number of groups changes, the selector's length assertion can stop the build after the intermediate file has been written. Use that file to determine which name needs to be added and where.

**Check every name against its group membership.** The selector assigns names by position using `zip(raw, names)`. Its length assertion catches a count mismatch, but an ordering error can silently assign valid names to the wrong models.

For example, the first three hardcoded names are `Qwen4`, `Meta Muse Glimmer / Spark · Llama 4`, and `Qwen 2.5 / 3`. If a new intermediate group appears in the second position, its name must occupy the second position as well. Appending its name would shift the labels assigned to the intervening groups.

### 5. Handle the grouping outcome

#### Existing intermediate group

- [ ] Confirm that the new repository appears exactly once in the expected group's `models` list.
- [ ] Review whether the display name still describes the expanded membership.
- [ ] Keep the number of hardcoded names unchanged.

For example, a source with the same complete measurement vector as the existing `Qwen 2.5 / 3` group joins that group even if its vocabulary size differs.

#### New intermediate group

- [ ] Insert a descriptive name at the position shown by the intermediate group file.
- [ ] Verify that the number of names equals the number of intermediate groups.
- [ ] Check whether removing the five reserved markers causes a merge.
- [ ] If a merge occurs, review the first group's surviving name and combined membership.
- [ ] If the group remains distinct, verify that the selector can distinguish it from every other reference group under the existing selection constraints.

### 6. Rebuild and test the reference

- [ ] Rerun the reference builder after any changes to names, probes, or loading behavior.

```sh
python build/build_reference.py
```

- [ ] Confirm that the build completes with its assertions enabled.
- [ ] Review the generated [reference catalog](../data/reference.json) and the updated [source manifest](../data/sources.json).
- [ ] Check that every intended repository appears exactly once in the final group memberships.
- [ ] Verify that each group's measurement list has the same length as the retained probe list.
- [ ] Verify that every set contains 12 distinct, valid probe indices.
- [ ] Confirm that all 50 sets are distinct and that each set distinguishes every pair of final groups on at least three probes.
- [ ] Confirm that the five reserved markers are excluded from selection.
- [ ] Review the generated reference version and compare the complete diff with the baseline.

[build/select_sets.py](../build/select_sets.py) prints group pairs with fewer than five distinguishing probes across the eligible pool. Investigate these diagnostics even when the build succeeds. The minimum enforced by the script is three.

If selection fails, inspect the affected group pairs and their measurements. Review candidate additions to [build/probes.py](../build/probes.py) while preserving the final five reserved positions. Rebuild and recheck existing groups after any probe change.

### 7. Update the inventory and notices

- [ ] Update published inventory counts to match the reviewed manifest and final reference.
- [ ] Add the upstream repository to [THIRD-PARTY-NOTICES.md](../THIRD-PARTY-NOTICES.md) using a revision-pinned link.
- [ ] Verify that the revision in the notice matches the manifest.
- [ ] Review the final diff for unrelated revision changes, renamed groups, missing sources, and unintentionally bundled assets.

Follow the existing notice format, for example [Qwen/Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B/tree/c93e56b88723044caa5fb44d752795e41f7a0cc8).

For one additional source, the expected inventory depends on the grouping outcome.

| Outcome | Sources | Intermediate groups | Reference groups | Probe sets |
| --- | ---: | ---: | ---: | ---: |
| Current baseline | 42 | 30 | 27 | 50 |
| Joins an existing intermediate group | 43 | 30 | 27 | 50 |
| Creates an intermediate group that subsequently merges | 43 | 31 | 27 | 50 |
| Creates a distinct reference group | 43 | 31 | 28 | 50 |

These examples assume all existing sources and group relationships remain unchanged.

## Build limits and interpretation

[build/select_sets.py](../build/select_sets.py) retains up to 120 distinguishing probe columns with unique measurement patterns. It attempts up to 500 candidate sets and requires 50 distinct qualifying sets of 12 probes each. A new group can make those constraints harder to satisfy.

The reference version is the first ten hexadecimal characters of a SHA-256 digest computed from the serialized reference before the version field is added. Review changes to the generated data alongside the version.

Group membership describes matching token-count measurements on the evaluated probes. It does not establish that two tokenizers behave identically on every input or that a particular model can be uniquely identified. The selection assertions establish separation within the generated reference. They do not measure identification accuracy. Any published accuracy figure must link directly to the dated public report that supports it.

## Run regression checks

```sh
./build.sh
python3 -m unittest discover -s tests
python3 eval/replay_reports.py
```

Check the resulting set IDs, counts and rankings against a clean copy of the old reference. A new version invalidates the version-specific [quickstart](getting-started.md) and its [test](../tests/test_docs_example.py). Regenerate the fixture and screenshot from the new set, review the updated image and change only its exact digest in [the publication checker](../build/check_public.py). Rebuild the [playground](playground.md) before shipping it. Keep results for previous reference versions clearly labeled.

## Redistribution boundaries

[THIRD-PARTY-NOTICES.md](../THIRD-PARTY-NOTICES.md) describes the comparison catalog as derived measurements, identifiers, and source hashes. Adding a reference does not authorize packaging the upstream tokenizer.

Keep downloaded tokenizer files, chat templates, model cards, configurations, and model weights out of the catalog contribution. The notices identify three explicitly packaged playground profiles as exceptions for tokenizer distribution. Review upstream terms separately before proposing any additional packaged profile.
