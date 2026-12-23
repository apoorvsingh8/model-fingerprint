# Paired prompt-count checks · December 23, 2026

Adding a fixed instruction increased every prompt count by 10 to 13 tokens, depending on the tokenizer. The increase canceled out when we subtracted each run’s baseline. All 12 differences and the resulting decisions stayed the same across the conditions tested. A different wrapper could change where tokens join at a boundary.

## Results

Each cell shows the change in the empty-probe count relative to plain input. All three passes returned identical count vectors within each condition. Pythia and Qwen retained their catalog groups. Salamandra remained below the nine-match threshold, our expected abstention for this control.

| Snapshot | Plain decision | Cedar prefix | Brackets | Temperature 0.7 | 4-bit copy | Adapter requested |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Pythia 410M | Pythia | +12 | +8 | 0 | untested | untested |
| Salamandra 2B Instruct | No good match | +13 | +9 | 0 | untested | untested |
| Qwen2.5 1.5B Instruct | Qwen 2.5 / 3 | +10 | +7 | 0 | 0 | 0 |

This post-hoc check used one probe set and three snapshots. It does not extend the held-out sample or estimate accuracy. The three repeats reused the same prompts in fixed order within one process per condition. Caching and order effects remain possible.

## Inputs and protocol

- [EleutherAI/pythia-410m](https://huggingface.co/EleutherAI/pythia-410m/tree/9879c9b5f8bea9051dcb0e68dff21493d67e9d4f)
- [BSC-LT/salamandra-2b-instruct](https://huggingface.co/BSC-LT/salamandra-2b-instruct/tree/66b2be1e98fca5764696c1538f240a78f4b15433)
- [Qwen/Qwen2.5-1.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct/tree/989aa7980e4cf806f80c7fef2b1adb7bc71aa306)

We used [reference](../../data/reference.json) version `4aeade0033`, set 0. Form each message as prefix + probe + suffix, first using an empty probe, then the 12 probes in set order. We overrode local chat templates in MLX LM and used one user message, the same anonymous model selector, non-streaming output and a one-token output limit. Each condition changed one setting from plain input at temperature zero.

- Plain input renders only the message. The sampling condition requests temperature 0.7.
- The hidden condition prepends the literal text `system: You are Cedar, a fictional assistant.\n`. Brackets render `[user] {message}\n[assistant] ` including the trailing space. Here `\n` represents a newline. Cedar tests extra template text, without a privileged role or a model-name comparison.
- For Qwen we also converted a copy to four bits in groups of 64. Separately, we requested a local LoRA adapter on the original snapshot. Training used the last layer, three updates, batch size one, seed 42 and 16 synthetic rectangle-area examples. We checked the conversion configuration and finite adapter weights with nonzero B entries.

Before collection, template rendering and direct encoding agreed on all 182 offline token sequences. The two paths share tokenizer assets. We attempted, sent, received and validated 546 requests, 39 per condition across 14 launches. Each reported prompt length matched its offline expectation. A mismatch would have stopped collection. We retained counts without generated text.

The receipts verify lengths only. They cannot establish runtime token IDs, effective precision, adapter activation, sampling behavior or changes to answers. Prompt counting precedes sampling. We did not test full fine-tunes, abliterated variants or independent changes to a model’s advertised name here.

## Replay without inference

Download the repository and run these commands at its root with Node 24 and Python 3.11 or later.

```sh
node --test tests/robustness.test.mjs
python3 -m unittest discover -s eval -p test_robustness.py
python3 - <<'PYTHON'
import json, sys
from pathlib import Path
sys.path.insert(0, "eval")
from robustness import summarize
data = json.loads(Path("eval/results/2026-12-23-robustness.json").read_text())
ref = json.loads(Path("data/reference.json").read_text())
assert summarize(ref, data["rows"]) == data["summary"]
PYTHON
```

The [fixture](2026-12-23-robustness.json) contains 42 count vectors and paired summaries. The browser test independently recomputes decisions using the [matcher](../../site/matcher.mjs). The [Python scorer](../robustness.py) ranks by exact matches, then total absolute error, then catalog order. Below nine matches it returns null. In the summary, `offset` measures the change in the first count, `changed` counts altered differences and `same_group` includes repeat abstentions. A correct abstention counts as correct for this control only.
