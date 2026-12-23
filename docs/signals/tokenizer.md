# Tokenizer fingerprinting

Tokenizer fingerprinting compares changes in prompt token counts against stored reference values. Each set uses one baseline and 12 probes. The result identifies the reference group whose token counts best fit the observations.

A match provides evidence about tokenizer behavior. It cannot establish which model produced a response.

## Probe design

The [probe generator](../../build/probes.py) builds a pool of strings that expose differences in how tokenizers segment text. The pool includes multilingual text, emoji sequences, accented characters, long words, code, numbers, punctuation and whitespace. Repeated characters and seeded random strings test how segmentation changes with length and character distribution.

Each request places its probe between the same prefix and suffix. The baseline leaves the space between the delimiters empty.

| Request | Prompt |
|---|---|
| Baseline | `Repeat after me: «»` |
| Example probe | `Repeat after me: «你好世界 今天的天气怎么样»` |

Preserve the exact text, including whitespace, Unicode composition and delimiters. Even visually identical strings can produce different token counts.

## Fixed overhead and boundary merges

Let $C_0$ be the baseline prompt token count and $C_i$ the count for probe $i$. The measured delta is

$$
d_i = C_i - C_0
$$

If every request includes the same fixed overhead, subtraction cancels it. For example, adding 20 tokens to every request leaves all 12 deltas unchanged.

Tokenization can also change at the boundaries between the probe and its delimiters. A tokenizer might encode the adjacent delimiters in the baseline as one token, then split them when text appears between them. It might also merge part of a probe with a delimiter.

The delta therefore measures the change in the complete wrapped prompt. Counting the probe in isolation can give a different result. Use the reference prefix and suffix for both the baseline and the probes.

## Probe selection

The [set builder](../../build/select_sets.py) selects probes by comparing their stored deltas across reference groups.

1. Remove the five reserved markers and combine groups with identical delta vectors across the remaining pool.
2. For each pair of groups, count how many probes distinguish them. Verify that every pair differs on at least three probes.
3. Give greater weight to probes that distinguish pairs with few distinguishing probes. Retain up to 120 informative probes with distinct columns of reference values.
4. Build sets of 12 probes using randomized greedy selection. Prioritize pairs that still need distinguishing probes.
5. Accept a set only if every pair of groups differs on at least three selected probes. Keep 50 distinct sets.

The three-probe minimum applies to the stored reference groups. It does not guarantee that a live measurement will distinguish them.

The builder publishes the groups, probes, sets and wrapper in [data/reference.json](../../data/reference.json). The reference version is the first 10 hexadecimal characters of a SHA-256 digest of the serialized reference before the version field is added. Keep the version and set index together when recording measurements.

## Scoring and ties

The [matcher](../../site/matcher.mjs) subtracts the baseline from each of the 12 probe counts. For each reference group, it retrieves the expected deltas in the selected set’s order and computes two values.

- **Exact matches** count the positions where the measured and expected deltas agree.
- **Total error** sums the absolute differences across all 12 positions.

For measured deltas $d_i$ and expected deltas $e_i$, the total error is

$$
E = \sum_{i=1}^{12} |d_i-e_i|
$$

Groups rank by descending exact matches, then ascending total error. If both values tie, the stable sort preserves reference order. That order provides no evidence in favor of either group.

The verdict depends on the top exact-match count and its lead over the runner-up. Total error breaks ranking ties but does not contribute to the verdict.

| Verdict | Condition |
|---|---|
| Strong match | At least 11 exact matches and a lead of at least 3 exact matches |
| Likely | At least 9 exact matches when the Strong match condition is unmet |
| No good match | Fewer than 9 exact matches |

A tie for the highest exact-match count rules out a Strong match, even if one group has a smaller total error. A tied result can still receive a Likely verdict.

## Worked example with set 4

This synthetic replay uses reference version `4aeade0033`, set index `4`, a synthetic baseline of 20 and authentic stored deltas for **Meta Muse Glimmer / Spark · Llama 4**. It illustrates the ranking calculation without making a live inference or an accuracy claim.

For these fixtures, `identify run --set 4` produces the following output.

```json
{"version":1,"reference":"4aeade0033","set":4,"counts":[20,26,30,30,33,27,27,28,27,27,23,23,24]}
```

The first count is the baseline. Subtracting 20 from each remaining count gives the measured vector.

```json
[6,10,10,13,7,7,8,7,7,3,3,4]
```

The following table compares those measurements with the two highest-ranked groups returned by [`rank`](../../site/matcher.mjs).

| Probe | Count | Measured delta | Meta Muse Glimmer / Spark · Llama 4 | Qwen4 | Qwen4 absolute error |
|---|---:|---:|---:|---:|---:|
| p01 | 26 | 6 | 6 | 7 | 1 |
| p02 | 30 | 10 | 10 | 10 | 0 |
| p03 | 30 | 10 | 10 | 7 | 3 |
| p04 | 33 | 13 | 13 | 13 | 0 |
| p05 | 27 | 7 | 7 | 8 | 1 |
| p06 | 27 | 7 | 7 | 8 | 1 |
| p07 | 28 | 8 | 8 | 8 | 0 |
| p08 | 27 | 7 | 7 | 7 | 0 |
| p09 | 27 | 7 | 7 | 7 | 0 |
| p10 | 23 | 3 | 3 | 4 | 1 |
| p11 | 23 | 3 | 3 | 3 | 0 |
| p12 | 24 | 4 | 4 | 5 | 1 |

| Rank | Reference group | Exact matches | Total error |
|---|---|---:|---:|
| 1 | Meta Muse Glimmer / Spark · Llama 4 | 12 | 0 |
| 2 | Qwen4 | 6 | 8 |

The winner matches all 12 positions and leads by 6 exact matches. Both Strong match thresholds are satisfied, so the verdict is **Strong match**.

## Limitations

- **Shared tokenizers.** Multiple models can have identical reference values. The signal cannot distinguish models within such a group.
- **Reference coverage.** An unrepresented tokenizer can resemble a stored group. Even a perfect match on one set does not establish model identity.
- **Variable overhead.** Changes in request formatting, injected content or token accounting can alter the deltas. An error in the baseline affects every position.
- **Text transformations.** Unicode normalization, whitespace changes and escaping can alter tokenization before measurement.
- **Ordering and versioning.** The matcher expects the baseline first and all 12 probes in set order. A different order or reference version can produce misleading rankings.
- **Verdict interpretation.** The thresholds describe agreement with stored values. They provide no calibrated probability of correctness.

See [adaptive identification](../adaptive.md) for the broader identification workflow and [tokenizer research](../../research/tokenizers.md) for background on the signal.
