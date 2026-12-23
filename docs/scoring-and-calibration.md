# Scoring and calibration

Model Fingerprint uses prompt token counts to rank tokenizer groups. A group match can leave several checkpoints tied. The lab studies compared additional signals to distinguish checkpoints that share a tokenizer. Keep the count verdict, the lab result, and observations from chat separate.

## Fixed count scoring

The [matcher](../site/matcher.mjs) accepts an `IDENTIFY v1` line or 13 JSON responses in request order. The first count is the baseline. The remaining counts correspond to `p01` through `p12`. Each count must be a nonnegative safe integer. For JSON, select the set ID that matches the requests. The `IDENTIFY v1` line carries its own set ID.

Subtract the baseline from each probe count. For example, a baseline of 20 and a probe count of 27 give a measured delta of 7. A group expecting 7 earns one exact match. A group expecting 9 earns no match and adds 2 to its total absolute error.

The matcher ranks groups by exact matches out of 12, then by lower total absolute error. It assigns the verdict using only the exact-match scores of the top two groups.

| Verdict | Rule |
| --- | --- |
| **Strong match** | The leader scores at least 11 and leads the runner-up by at least 3. |
| **Likely** | The leader scores at least 9 and the strong-match rule does not apply. |
| **No good match** | The leader scores fewer than 9. |

A score of 11 against 8 gives **Strong match**. A score of 11 against 9 gives **Likely**. Even a 10–10 tie gives **Likely**. Lower absolute error can put one tied group first, but it cannot increase the score margin. These are [fixed verdict rules](../site/matcher.mjs), not calibrated probabilities.

## Adaptive selection and information gain

[Adaptive Python](adaptive.md) sends the baseline first and uses at most 12 more requests. It produces an `IDENTIFY v2` report. Keep the probe fields in their original order. The fixed Bash and Python sequences produce `IDENTIFY v1` reports.

After each probe, the planner adds the number of unused probes to each group’s exact-match count. This gives the highest final score the group can still achieve.

- **Unknown** applies when every group’s highest possible score is below 9.
- **Early match** requires at least 9 exact matches and a score strictly above every rival’s highest possible final score.
- **Continue** applies while the decision remains open.

For example, with two probes left, a leader on 9 can finish early if the closest rival has 6. That rival can reach only 8. A rival on 7 can still tie the leader, so the planner continues.

To choose the next probe, the planner keeps groups that can still reach both 9 and the leader’s current score. It selects the unused probe with the highest entropy across those groups’ expected deltas. Entropy measures how much the possible observations distinguish the remaining groups. For four groups, expected deltas of `2, 2, 5, 5` split the groups evenly and provide more information than `2, 2, 2, 5`. A probe predicting `2` for every group cannot distinguish them.

The [stopping rules](adaptive.md) protect the group decision. They can require more probes than the theoretical minimum.

## Lab signals and chat observations

The lab studies used two known references and three targets per test family. Two targets belonged to the reference gallery. The third was an unknown checkpoint absent from the gallery. The [first study](../eval/results/2026-12-23-study.md) and [replication](../eval/results/2026-12-23-replication.md) compared four rules.

| Rule | Evidence used |
| --- | --- |
| Tokenizer | A shared tokenizer left the references tied. The baseline chose the first reference. |
| Probability | Next-token distributions for identical prefixes, compared using Jensen–Shannon divergence in bits. |
| Behavior | Mismatches across 12 binary answers. |
| Combined | A weighted combination of probability distance and behavior mismatch. |

For the [probability signal](signals/probability.md), verify identical conditioning bytes and a common token boundary. Match vocabulary entries by exact token bytes. For example, `2061` includes a leading space and `61` does not. Equal vocabulary sizes cannot establish compatibility. Leave the tie unresolved if the mapping is ambiguous.

Use `exp(logprob)` only for natural log probabilities normalized over the full vocabulary. Renormalizing the returned alternatives discards information about the probability mass outside the list.

Keep chat observations separate from these lab measurements. An ordinary chat reply does not supply the controlled next-token comparison. The lab behavior rule used answers to a specific set of questions. Neither report establishes a way to convert chat replies into checkpoint identity probabilities.

## Fitted and fixed rules

In the [December 23, 2026 study](../eval/results/2026-12-23-study.md), development used Qwen2.5 0.5B and Qwen3 0.6B as references and Qwen2.5 1.5B as the unknown. The fitted combination assigned all weight to behavior. Testing used Pythia 160M and 410M as references and 70M as the unknown. Development used 32 prefixes and testing used 64 disjoint prefixes. The evaluator locked predictions before joining them to target labels.

The [December 23, 2026 replication](../eval/results/2026-12-23-replication.md) fixed equal weights before collection. Development used the same Qwen checkpoints with new questions. Training still selected the scale and rejection cutoff. No Pythia observations entered training or scoring. The held-out references were SmolLM2 135M Instruct and 360M base. The unknown was 1.7B Instruct.

The replication also required a strict lead in at least three quarters of consecutive eight-prefix blocks. With 64 test prefixes, that means at least six of eight blocks. Each block reused the same 12 behavior scores, so this check measured sensitivity to prefix selection.

## Reading the held-out results

**Top 1** measures how often the first-ranked reference was correct for the two known targets before rejection. **Correct and accepted** also uses those two targets as its denominator. Rejecting a known target counts as a failure on that measure. **Coverage** counts accepted targets out of all three, including the unknown. **Unknown rejected** records the outcome for the single absent checkpoint.

| Public report | Rule | Top 1 before rejection | Correct and accepted | Coverage | Unknown rejected | ECE |
| --- | --- | ---: | ---: | ---: | --- | ---: |
| [2026-12-23 study](../eval/results/2026-12-23-study.md) | Tokenizer | 50% | 1/2 | 3/3 | No | 0.1667 |
| [2026-12-23 study](../eval/results/2026-12-23-study.md) | Probability | 100% | 2/2 | 2/3 | Yes | 0.3333 |
| [2026-12-23 study](../eval/results/2026-12-23-study.md) | Behavior | 50% | 0/2 | 0/3 | Yes | 0.1667 |
| [2026-12-23 study](../eval/results/2026-12-23-study.md) | Fitted combination | 50% | 0/2 | 0/3 | Yes | 0.1667 |
| [2026-12-23 replication](../eval/results/2026-12-23-replication.md) | Tokenizer | 50% | 1/2 | 3/3 | No | 0.1667 |
| [2026-12-23 replication](../eval/results/2026-12-23-replication.md) | Probability | 100% | 2/2 | 2/3 | Yes | 0.1781 |
| [2026-12-23 replication](../eval/results/2026-12-23-replication.md) | Behavior | 100% | 0/2 | 0/3 | Yes | 0.1116 |
| [2026-12-23 replication](../eval/results/2026-12-23-replication.md) | Equal-weight combination | 100% | 2/2 | 2/3 | Yes | 0.1724 |

Top 3 cannot distinguish these rules because the gallery contains only two candidates in both the [study](../eval/results/2026-12-23-study.md) and the [replication](../eval/results/2026-12-23-replication.md).

## Calibration and unknown rejection

Expected calibration error (ECE) compares the mean pre-rejection score in each score bin with the fraction of correct first choices in that bin. Weight each absolute gap by the fraction of targets in the bin and sum the weighted gaps.

$$
\mathrm{ECE}=\sum_{b:\,n_b>0}\frac{n_b}{N}
\left|\mathrm{accuracy}_b-\mathrm{mean\ score}_b\right|
$$

The denominator is **all three targets per rule**, including rejected targets and the unknown. Each checkpoint contributes one observation. Neither the 64 prefixes nor the 12 answers count as separate targets. The unknown has no correct candidate, so its first choice is incorrect even if the rejection rule later abstains.

In the [first study](../eval/results/2026-12-23-study.md), the probability rule gave the unknown a pre-rejection score above 0.999 and still rejected it. In the [replication](../eval/results/2026-12-23-replication.md), behavior had the lowest ECE and rejected every target. Read ECE alongside coverage, correct acceptances, and unknown rejection. Three targets cannot validate confidence estimates, and a single unknown cannot establish a reliable rejection rate.

## Failure modes

- **Behavior can lose all separation.** All three Pythia targets produced identical binary answer profiles. The fitted combination abstained on all three and failed the improvement criterion in the [first study](../eval/results/2026-12-23-study.md).
- **Exact agreement can hide missing rows.** In the [first study](../eval/results/2026-12-23-study.md), the known targets exactly repeated 57 of 64 and 64 of 64 probability rows. Only the second met the stricter replay definition requiring every row, identical supports, log scores within 0.000001, and 12 matching behavior bits.
- **A zero cutoff is sensitive to small changes.** In the [replication](../eval/results/2026-12-23-replication.md), probability and combined rules accepted only zero distance. The known targets repeated all comparable rows, but only 57 and 56 of 64 were available. Neither achieved complete replay. Adding behavior showed no measurable advantage over probability alone.
- **A shared tokenizer leaves checkpoint identity unresolved.** The baseline’s first-reference tie break identified one of two known targets and accepted the unknown in both the [first study](../eval/results/2026-12-23-study.md) and the [replication](../eval/results/2026-12-23-replication.md). Keep a tokenizer-group verdict separate from any checkpoint claim.

For a chat comparison, the [CLI matcher](../src/identify/signal_match.py) averages probability and behavior distances equally and requires a strict lead with at least six of eight supporting blocks. It uses no lab rejection cutoff. A displayed preference can still be wrong when both candidates are poor fits. See [the CLI instructions](cli.md#compare-signal-profiles).
