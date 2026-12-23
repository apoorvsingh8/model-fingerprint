# Behavioural signals

Behavioural signals describe how a model answers a set of prompts and how often its answers agree across repeats. Each item has an ID, a category, a prompt, a scoring rule and an expected answer. Choose the rule and answer before collecting responses so you can verify what each score means.

## Categories

The [behavioural research notes](../../research/behavior.md) describe eight categories. The examples below illustrate how to design original items.

| Category | Example check |
| --- | --- |
| `reasoning` | Ask how many seats remain if 7 of 19 are taken. Expect `12`. |
| `code` | Ask for a Python expression that squares `x`. Expect `x ** 2`. |
| `multilingual` | Ask “¿Cuánto es ocho más cinco?” and request digits only. Expect `13`. |
| `instruction` | Ask for only the last word of “red green blue”. Expect `blue`. |
| `json` | Request an object with `ready` set to the boolean `true`. |
| `knowledge` | Ask for the chemical symbol for gold. Expect `Au`. |
| `ambiguity` | Ask whether “bank” means a riverbank or a financial institution without context. Allow `unclear` as a reply. |
| `consistency` | Repeat a prompt asking for the first month of the year and compare the replies. |

## Scoring rules

The [scorer](../../eval/behavior.py) applies one rule per item. The category groups results independently of the rule.

- `exact` trims surrounding whitespace and applies Unicode NFC normalization. ` Au ` matches `Au`, but `au` fails.
- `fold` also applies Unicode case folding. `January` and `JANUARY` match.
- `json` compares a parsed object with the expected object. Key order can vary, but array order and value types matter. `{"ready":1}` fails against `{"ready":true}`. Duplicate keys and floating-point numbers are rejected.
- `python` compares Python expression syntax trees without executing code. `(x ** 2)` matches `x ** 2`. The mathematically equivalent `x * x` has a different tree and fails. A match alone cannot establish functional correctness.

## Lab evaluation and chat collection

The paired lab summary expects two responses per item under comparable conditions. The [chat collector](../../src/identify/signals.py) takes 12 behavioural items and a scorer. Its completion reader accepts both `stop` and `length` finish reasons. A `length` finish signals possible truncation. The collector counts length stops separately and scores a truncated or empty answer as zero. It does not export response text.

The scorer receives the response text without a finish reason. It counts `None` as missing. A response exceeding 4,096 UTF-8 bytes counts as incorrect. Python expressions have a stricter 1,024-byte limit. The scorer does not shorten overlong answers before comparison.

## Reading the results

For a chat comparison, the [matcher](../../eval/matched.py) counts the fraction of 12 checks on which the target and reference differ. If they disagree on three checks, the distance is 0.25. Two wrong answers on the same item add no distance, even when their text differs. The chat profile does not include repeated measurements.

For a paired lab summary, report correct, observed and missing answers alongside complete pairs and pairs with identical normalized text.

- **Accuracy** divides correct answers by observed answers.
- **Agreement** divides identical normalized pairs by complete pairs.

Leave either rate undefined when its denominator is zero. Agreement applies across all categories. Two identical wrong answers agree, while two JSON objects with different key orders can both pass without agreeing as text.

Small samples yield unstable estimates, and two repeats reveal little about the range of possible replies. Review ambiguous items for other defensible answers. Keep prompts, rules, categories and collection conditions comparable across evaluations. Knowledge answers provide topic-specific evidence. These checks alone cannot establish a training cutoff or a model’s identity.
