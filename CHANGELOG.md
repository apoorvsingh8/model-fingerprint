# Changelog

## Unreleased

- Added a local fixture workflow for chat and raw completion counts, with verified marker input and separate route reports. See [Extended references](docs/extended.md).

- Added an optional matched-control panel and offline classifier. Only repeatable, observable markers can narrow the candidate list.

- Added a local reference builder that selects a minimum set of added-token markers for each group and records unresolved comparisons. The hosted matcher is unchanged.

## Public baseline

- Introduced a static web app that generates Bash and Python scripts for local use.
- Added a 13-call collection sequence covering one baseline and 12 probes.
- Added counts-only browser scoring from a single `IDENTIFY v1` line.
- Included a pinned reference collection covering 42 sources, 27 groups, and 50 sets, with 120 candidates retained.
- Documented the site build, tests, and pinned reference rebuild.

This baseline has no standalone CLI and makes no accuracy claim.
