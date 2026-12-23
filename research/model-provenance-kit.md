# Can weight comparisons explain a tokenizer tie?

Two checkpoints can give the same token counts on every probe and still have different weights. A person with both snapshots can investigate that difference offline. A person with only the counts cannot use it to identify which checkpoint served a request.

## What the toolkit measures

Cisco's [Model Provenance Kit](https://github.com/cisco-ai-defense/model-provenance-kit/tree/751c96ad59ed9254740d9b8f0a74fe0352bc1a2b) supports direct snapshot comparisons and searches against a reference database. Its [scoring description](https://github.com/cisco-ai-defense/model-provenance-kit/blob/751c96ad59ed9254740d9b8f0a74fe0352bc1a2b/README.md#scoring) separates three questions.

- **Do the tokenizers look alike?** A pairwise comparison considers structural features and vocabulary overlap. The scan omits the vocabulary comparison. These scores provide context for the verdict.
- **Do the weights look related?** Five measurements compare embedding relationships, normalization layers, layer energy, embedding norms and layer statistics. Missing measurements change the relative contribution of the remaining ones. Record which measurements were available alongside every score.
- **Is there enough evidence?** Without usable weight evidence the toolkit can report an unverified architecture comparison. Database scans need separately downloaded weight fingerprints for the full comparison.

A high similarity score may support common ancestry. It cannot establish that two snapshots are identical or tell which one is running behind a remote API.

## Proposed offline experiment

Before evaluating any held-out pairs, fix the tool revision, supported formats, snapshot digests, reference database version, probe set, decision thresholds and missing-data rules. Keep related checkpoints in one split. Use independently documented training lineage as the answer key.

1. Include identical snapshot copies, documented derivatives, and independently trained models with shared tokenizers. Include different-tokenizer pairs as a control. Keep quantized variants in a separate reporting stratum.
2. Record [ordinary group decisions](../docs/evaluation.md) with identical framing. Select tied pairs using the frozen rule. Keep the answer key separate from the scorer.
3. Compare both snapshots directly. Record tokenizer and architecture similarities separately from weight measurements. Run database scans as a separate experiment. Track unsupported formats and missing fingerprints.
4. For tied pairs, report correct and incorrect lineage decisions and unresolved pairs over all scheduled pairs. Report false matches on independent models and missed relationships on derivatives separately. Never count a missing comparison as evidence against shared ancestry.

## Evidence and limits

Confidence is high about the documented interface at the linked revision. This is a source review and proposed experiment. We have no measurements of the toolkit's ability to distinguish particular shared-tokenizer families. The browser does not download weights or run this toolkit.
