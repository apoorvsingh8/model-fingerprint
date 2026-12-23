# Browser encoder parity · December 23, 2026

We compared the JavaScript encoder in Node.js 24 against the pinned tokenizer files loaded with Python tokenizers 0.22.2. We disabled automatic framing tokens. The comparison checked the ordered IDs, byte representation and unambiguous added-token flags. No model endpoint was involved.

| Profile | Compared inputs | Mismatches | JSON bytes | Gzip bytes |
| --- | ---: | ---: | ---: | ---: |
| Qwen2.5 7B Instruct | 1,021 | 0 | 4,278,566 | 1,635,697 |
| Phi-4 | 1,573 | 0 | 2,516,536 | 1,064,432 |
| Muse Glimmer 1.5 30B | 1,742 | 0 | 9,935,457 | 3,907,599 |

The corpus combines the reference probes, Unicode and whitespace boundaries, sampled added tokens and 512 seeded random mixtures per profile. An additional 79 synthetic checks covered merge precedence, partial bytes, input limits and repeatability. The different input totals reflect the available added tokens.

After preparing the [pinned caches](../../research/lineage.md), run `python3 build/playground.py` followed by `python3 build/check_playground.py` from the repository root. Generated sizes can vary by compression library. See [third-party notices](../../THIRD-PARTY-NOTICES.md) for the exact revisions, modifications and license files.

These measurements cover the selected inputs and profiles. Matching IDs here cannot establish the chat wrapper, endpoint settings, tokenizer revision or model weights in a hosted service. The input limit is 4,096 UTF-16 code units. Qwen normalizes ordinary text to NFC. A byte boundary may fall inside a Unicode character.
