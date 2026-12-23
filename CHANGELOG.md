# Changelog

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
