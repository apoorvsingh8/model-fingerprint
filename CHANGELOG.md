# Changelog

## v0.8.0

- Expanded the guide with CLI setup, online and offline commands, profile privacy and browser data flow.
- Added a [release report](docs/report.md) covering the evidence and limits of tokenizer identification.
- Documented [paired robustness checks](eval/results/2026-12-23-robustness.md) across 14 configurations, including the fixed prefix offset and the limits of verifying adapter activation.
- Kept keyboard focus visible when the model directory loads. Corrected the guide heading hierarchy and added [accessibility and initial load checks](docs/accessibility.md).

## v0.7.0

- Added optional `identify signals` collection and offline `identify match` comparison for two compatible reference profiles and a target.
- Added a local comparison viewer and [usage and privacy guidance](docs/cli.md#compare-signal-profiles).
- Published the [failed first transfer](eval/results/2026-12-23-study.md) and [separate equal-weight replication](eval/results/2026-12-23-replication.md). The chat comparison reports relative distances without identity probabilities.

## v0.6.0

- Added [custom references](docs/custom-references.md) from local tokenizer files, user-downloaded Hub snapshots and individual CLI results. Profiles can be exported and reimported.
- Added shared probe coverage and scores to fixed and adaptive matches, CLI comparisons, print and CSV. Bundles use version 2 when custom profiles are present.
- Verified [profile round trips and ranking](eval/results/2026-12-23-profiles.md) for all 27 groups across 50 sets.

## v0.5.0

- Added an optional browser playground for side-by-side token IDs, boundaries and counts across three pinned tokenizers.
- Compared 741 pairs of base vocabularies and documented the difference between shared token IDs and model ancestry.
- Added model comparison for 42 pinned revisions with template counts and separate parent trees. The identification page and guide now defer reference downloads until needed.

## v0.4.0

- Added a local Python CLI for fixed and adaptive measurements, paired chat templates, offline reports, comparisons and fresh drift checks.
- Added browser imports of individual CLI results, an optional saved baseline, JSON and CSV exports, and print layouts.
- Added checks for incompatible probe sets, missing measurements, unstable controls and changed counts. Matching counts alone cannot establish model identity.

## v0.3.0

- Added an optional chat template comparison with a local Python script. It checks both message structure and repeatability. Tool definitions and assistant continuations are opt-in.
- Added a browser report with matching references, conflicting counts and missing evidence. It checks whether one fixed offset explains both sets of measurements.
- Added 17 template file digests while preserving the existing tokenizer counts. Of 42 source entries, 33 have usable user controls.
- Published a controlled study of four checkpoints. The public catalog matched one known configuration. The other three known configurations and all four negative controls had insufficient evidence.

## v0.2.0

- Added [Adaptive Python](docs/adaptive.md). It chooses probes from the current set and can stop early when score bounds settle the tokenizer group decision.
- Added local replay of ordered `IDENTIFY v2` lines, a candidate table, evidence for each measured signal and explicit limits on what a match tells you. Fixed scripts and manual JSON still work.
- Compared 12 paired runs on four reused checkpoints. Both methods agreed with the expected group or abstention in every pair. Adaptive runs averaged 10.5 requests overall and 11 on the evaluation split, versus 13 for full runs. This small sample cannot establish general accuracy.

## v0.1.0

- Published a [paired evaluation](docs/paired-study.md) of the ordinary and extended checks on four open checkpoints.
- Added an [offline evaluation harness](docs/evaluation.md) for freezing test plans, checking collection coverage and replaying complete splits.
- Added a local workflow for comparing references that tie on ordinary token counts. The builder selects markers and spaced controls from pinned files. Separate chat and raw completion reports classify each measurement as observable, neutralized, rejected or inconclusive. Only observable measurements narrow the group. See [Extended references](docs/extended.md) for setup and limits.
- Added a guide to interpreting ties. The browser still compares groups using one baseline and 12 probes.

## Public baseline

- Introduced a static web app that generates Bash and Python scripts for local use.
- Added a 13-call collection sequence covering one baseline and 12 probes.
- Added counts-only browser scoring from a single `IDENTIFY v1` line.
- Included a pinned reference collection covering 42 sources, 27 groups, and 50 sets, with 120 candidates retained.
- Documented the site build, tests, and pinned reference rebuild.

This baseline has no standalone CLI and makes no accuracy claim.
