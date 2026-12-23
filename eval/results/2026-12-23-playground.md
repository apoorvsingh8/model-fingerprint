# Browser encoder parity · December 23, 2026

We compared the JavaScript encoder in Node.js 24 against the pinned tokenizer files loaded with Python tokenizers 0.22.2. We disabled automatic framing tokens. The comparison checked the ordered IDs, byte representation and unambiguous added-token flags. No model endpoint was involved.

| Profile | Compared inputs | Mismatches | JSON bytes | Gzip bytes |
| --- | ---: | ---: | ---: | ---: |
| Qwen2.5 7B Instruct | 1,021 | 0 | 2,454,774 | 966,816 |
| Phi-4 | 1,573 | 0 | 1,500,203 | 629,820 |
| Muse Glimmer 1.5 30B | 1,742 | 0 | 7,271,289 | 2,840,797 |

The version 2 files keep the initial vocabulary entries and reconstruct the rest from merge dependencies. Merge priority stays in its original order. We independently checked all 451,995 base entries, 691,189 ordered merge rules and 2,166 added-token records against the source files. The three downloads total 4,437,433 compressed bytes. Only the selected profiles load.

In Chrome on a local build we compared Glimmer with Qwen and then Glimmer with Phi. For each pair, all 13 offline inputs produced the expected ordered IDs on both sides, including empty text, markup, mixed scripts and emoji. We checked light and dark layouts at 320 and 1,280 pixels. The playground requested no encoder files on startup and made no requests during offline comparisons. The checks found no console errors, storage entries in localStorage or sessionStorage, or content security policy violations.

The corpus combines the reference probes, Unicode and whitespace boundaries, sampled added tokens and 512 seeded random mixtures per profile. An additional 79 synthetic checks covered merge precedence, partial bytes, input limits and repeatability. The different input totals reflect the available added tokens.

After preparing the [pinned caches](../../research/lineage.md), run `python3 build/playground.py` followed by `python3 build/check_playground.py` from the repository root. Generated sizes can vary by compression library. See [third-party notices](../../THIRD-PARTY-NOTICES.md) for the exact revisions, modifications and license files.

These measurements cover the selected inputs and profiles. Matching IDs here cannot establish the chat wrapper, endpoint settings, tokenizer revision or model weights in a hosted service. The input limit is 4,096 UTF-16 code units. Qwen normalizes ordinary text to NFC. A byte boundary may fall inside a Unicode character.
