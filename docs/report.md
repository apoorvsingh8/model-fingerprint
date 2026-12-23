# Model Fingerprint v0.8.0 release report

Model Fingerprint compares token counts from an unknown system with a public tokenizer catalog. It can narrow the candidate list and show which observations distinguish tokenizer groups. Models that share a tokenizer can produce identical counts. A match cannot establish the exact checkpoint, provider, or model behind a chat interface.

The [public repository](https://github.com/apoorvsingh8/model-fingerprint) contains the source and documentation. The [releases page](https://github.com/apoorvsingh8/model-fingerprint/releases) lists available release artifacts.

## What the comparison measures

The browser and CLI compare 13 counts. One serves as the baseline, and the other 12 contribute differences from that baseline. Adaptive mode requests 5–13 counts, depending on how quickly the observations distinguish candidates. The [reference catalog](reference-data.md) covers 42 sources across 27 tokenizer groups, with 120 probes organized into 50 sets.

Optional local checks provide supplemental evidence. They do not silently change the count ranking. See [how it works](how-it-works.md) for the comparison process and [limitations](limitations.md) for interpreting ties, incomplete observations, and systems outside the catalog.

## Comparing chats that share a tokenizer

A separate workflow compares a target chat profile with two candidate profiles. Each profile requires 76 logical calls. Confirm that collection settings are compatible across all three profiles before asserting compatibility in the [CLI](cli.md).

Run the comparison offline with `identify match target.json a.json b.json --compatible`. Keep the profiles private because their encoded bytes are reversible. The browser consumes a separate comparison summary.

The combined score gives equal weight to two components. One measures mean Jensen–Shannon divergence in bits across comparable probability rows. The other measures the fraction of disagreements across 12 binary behavior checks. The overall leader must win outright and lead in at least six of eight blocks. The comparison needs at least 32 comparable prefixes out of 64 overall and four of eight for a block to count. The [scoring and calibration guide](scoring-and-calibration.md) explains the decision rules. These scores provide no validated confidence estimate for remote systems or guarantee that an unknown model will be rejected.

## What the evidence supports

In the [December 23 Qwen-to-Pythia study](../eval/results/2026-12-23-study.md), the combined rule developed on Qwen failed to transfer to Pythia. The combined and behavior-only methods rejected every case, identifying neither known target. Tokenizer evidence identified one of two known targets, and probability evidence identified both. The probability and combined methods rejected the single unknown.

The [December 23 SmolLM2 replication](../eval/results/2026-12-23-replication.md) precommitted to equal weights. Tokenizer evidence identified one of two known targets and accepted the unknown. The combined method identified both known targets and rejected the unknown, tying probability evidence alone. Before rejection, expected calibration error was 0.1724 across just three cases.

In both the [initial study](../eval/results/2026-12-23-study.md) and the [replication](../eval/results/2026-12-23-replication.md), known targets were exact repeats on comparable probability rows, and the probability cutoff was zero. These cases offer little evidence about how the rule handles variation between independent collections.

The [timing study](../eval/results/2026-12-23-timing.md) supports giving timing no weight. The [public template catalog study](../eval/results/2026-12-23-templates.md) found one match and insufficient evidence in three cases. In a [four-checkpoint CLI study](../eval/results/2026-12-23-cli.md), Python and JavaScript agreed on 66 unordered pairs per mode. That agreement checks implementation consistency and says nothing about identification accuracy. The [evaluation guide](evaluation.md) describes the protocols and their scope.

In the [catalog comparison](../eval/results/2026-12-23-comparison.md), 19 of 861 pairs tied on all 120 probes. In [post-hoc serving checks](../eval/results/2026-12-23-robustness.md), two groups and one abstention stayed stable across fixed template and sampling changes. Qwen counts also stayed stable with a four-bit copy and an adapter requested. Those counts cannot verify how weights were used. See the [research review](research.md) for related work and alternative signals.

## Architecture and release procedures

The browser is a static application that compares observations against generated reference data. The CLI supports local collection and offline comparison. The [architecture guide](architecture.md) describes how the browser, CLI, and reference data fit together.

1. Follow [getting started](getting-started.md) to run a comparison. Review generated scripts before running them locally and test only endpoints you are authorized to use. Saving a baseline requires explicit opt-in. See [privacy and security](privacy-and-security.md) for data handling guidance.
2. Follow the [reference data guide](reference-data.md) to rebuild the catalog and the [development guide](development.md) to rebuild the application.
3. Use the [evaluation procedures](evaluation.md) to check results and the [development guide](development.md) for release preparation and publication steps.

For a static deployment, build with the [playground assets](playground.md) and publish the contents of `dist/` together under one path on an HTTPS static host. Preserve subdirectories, serve JavaScript modules with a JavaScript media type and restrict scripts and connections to the same origin. Verify the app, guide and playground in both themes at phone and desktop widths. Check that encoder downloads wait for selection. Keep the previous directory available for rollback.

## Roadmap

The next priorities are to evaluate additional held-out model families, repeat remote comparisons with independently collected profiles and explicit consent, and expand open-set tests with more unknown models. These tests should help establish how often the comparison rejects genuine matches or accepts unfamiliar systems.
