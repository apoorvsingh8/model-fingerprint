# Paired tokenizer evidence across four open checkpoints

December 23, 2026

Ordinary rankings were unchanged across three repeats per checkpoint. In each split, the first checkpoint matched its expected tokenizer group and the second correctly produced an abstention.

| Split | Checkpoint | Ordinary result |
|---|---|---|
| Development | Pythia 410M | Expected group |
| Development | Salamandra 2B Instruct | Abstained |
| Held out | Qwen2.5 1.5B Instruct | Expected tied group, Qwen2.5 / Qwen3 |
| Held out | Phi 1.5 | Abstained |

For Qwen2.5 1.5B Instruct, the marker evidence was uniquely compatible with the Qwen2.5 reference within the tied group in all three repeats on both chat and raw routes. No other marker panel activated. Of the eleven groups with tied references, eight had candidate markers. This check exercised one of those eight.

## Protocol

An isolated MLX server loaded one checkpoint at a time. Ordinary requests used a literal single-user wrapper, an anonymous model ID, temperature zero and a limit of one completion token. We used the first probe set from the [pinned reference](../data/reference.json). Each checkpoint received three runs of 13 ordinary calls. Repeats measure consistency within one checkpoint.

The marker panel tested one marker in two text contexts. Within each of the three runs, each context and route received two repeats apiece of the baseline, spaced control and literal marker. The check comprised 156 ordinary calls and 72 marker calls.

## Scope and limitations

We classified a tokenizer as unknown when it was structurally absent from the reference set and differed from all 42 references on both screening panels. The held-out split included only one unknown. Some model families also appeared in earlier experiments. Two earlier pilots lacked complete blind controls. We kept those records separate and froze the new inputs and decision rules before collection.

The marker result applies only to the tested tie, wrappers and routes. Unsupported ties remain unresolved, and other prompt templates may change the evidence. The result identifies a compatible tokenizer within one group. It cannot identify the exact checkpoint or its size, estimate general accuracy, or calibrate confidence.
