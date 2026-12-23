# Research index

## Baseline scope

| Measure | Count |
| --- | ---: |
| Reference sources | 42 |
| Groups | 27 |
| Sets | 50 |
| Candidates retained | 120 |
| Baseline calls per run | 1 |
| Probe calls per run | 12 |
| Total calls per run | 13 |

## What the comparison measures

The generated script collects token counts for a baseline and 12 probes. The app reads those counts from the `IDENTIFY v1` line and scores them in the browser against the reference collection.

Similar counts can occur across models that share a tokenizer. Endpoint processing can also change the counts reported for a request. Treat a match as evidence of a similar count pattern. The reference totals describe coverage and do not measure identification accuracy.

## Rebuild the pinned reference

Use a Python 3 environment with `pip` and `python` pointing to that environment. From the repository root, run the following commands.

```sh
pip install -r requirements.txt
python build/build_reference.py
```

Review the resulting changes against the baseline totals above. To rebuild the site and run the tests, use Node.js 24 and Python 3.

```sh
./build.sh
node --test
```

See the [guide](../site/docs/index.html) for the collection workflow and [CONTRIBUTING.md](../CONTRIBUTING.md) for review expectations.

## Shared tokenizer groups

[Tokenizer component inventory](tokenizers.md) compares 26 references across 11 groups, including revision-specific metadata and local marker measurements.

[Offline provenance comparisons](model-provenance-kit.md) explains how to test whether weight evidence helps interpret a count tie when both snapshots are available.

## Adaptive identification

[Choosing the next probe](adaptive.md) explains how to prioritize informative measurements and when a partial observation guarantees the same top group as the full set.

## Chat templates

[Paired message counts](templates.md) covers serving overrides, controls for hidden prefixes, and when a template comparison must remain inconclusive.

## Model lineage and vocabulary overlap

[Compare pinned model cards and configurations](lineage.md) and inspect the difference between a declared parent and shared token IDs.

## Differential counts in the wild

[Ox Alpha and the limits of a perfect count match](ox-alpha.md) compares the original measurements, the updated candidate set and the later provider disclosure.

## Attribution and confidence

[Attribution evidence](attribution.md) reviews alternatives when models share a tokenizer. The [proposed validation protocol](confidence-protocol.md) describes how to compare partial probability distributions, control for serving conditions and test calibration before reporting confidence.

[Behavior checks](behavior.md) explains the [24 original prompts](../eval/behavior_cases.json), how the scoring rules work and why consistency alone cannot establish identity.

Compare the [failed transfer](../eval/results/2026-12-23-study.md) with the [equal-weight replication](../eval/results/2026-12-23-replication.md). The [paired controls](../eval/results/2026-12-23-robustness.md) examine prompt counts under serving changes separately.
