# Chat template comparison · December 23, 2026

The [recorded counts](2026-12-23-templates.json) support two separate comparisons. With the tokenizer held fixed and the configured format included, the controlled catalog identified four of four known formats and rejected the unlisted format on all four checkpoints. The public catalog returned one compatible reference across eight configurations.

| Split | Checkpoint | Known format | Controlled result | Public result for known format |
| --- | --- | --- | --- | --- |
| Development | Pythia 410M | Plain | Plain | Insufficient evidence |
| Development | Salamandra 2B Instruct | Native | Native | Insufficient evidence |
| Evaluation | Qwen2.5 1.5B Instruct | Native | Native | Qwen2.5 7B Instruct |
| Evaluation | Phi 1.5 | Bracket | Bracket | Insufficient evidence |

Each checkpoint also ran once with an unlisted format. All four of these configurations had insufficient evidence in the public catalog. Missing references prevent a categorical rejection. A match to the 7B reference from a 1.5B checkpoint illustrates why template compatibility alone cannot identify weights.

## Procedure

We froze the cases and scoring rules before collecting counts. Development ran first. We used one local MLX process per configuration. Each process repeated the same collection three times. Each collection sent two variants of four requests in order, using the [probe fixtures](../../build/templates.py). A user message came first, then a system and user exchange, a multi-turn exchange, and the original user message. All requests used temperature zero, a one-token completion limit and no streaming. We omitted tool definitions and assistant continuation because their handling was unverified.

All 192 requests completed. Repeated counts agreed within and across collections. Each JSON row records one shared pair of observed vectors, the number of collections and all three collections’ combined request count. Each controlled reference vector lists user, system and multi-turn counts in that order. The fixed tokenizer catalog contained three deliberately distinct synthetic formats and a native template where available. Plain and bracket were explicit choices for checkpoints without a native template. We excluded the negative control from the catalog.

We tested the [matcher](../../site/templates.mjs) with anonymized labels, reversed candidate order and separate synthetic offsets. Independent arithmetic confirmed every controlled comparison. The matching rule requires one additive offset across both variants. A mismatch invalidates that candidate. Incomplete coverage prevents a positive match.

## Limits

These are reused checkpoints and repeated measurements. Synthetic wrappers deliberately use different per-message overhead. The evaluation establishes behavior on these configurations only. The controlled catalog uses prior knowledge of the tokenizer and cannot stand in for the [public catalog](../../site/template-reference.json). See [usage and interpretation](../../docs/chat-templates.md) for a separate offline tool-definition comparison.
