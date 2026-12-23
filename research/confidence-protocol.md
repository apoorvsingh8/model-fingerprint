# Confidence protocol for models sharing a tokenizer

A tokenizer match narrows the candidate set. Distinguishing models within that set requires independent evidence. This protocol is untested. No product confidence estimate is established.

## Literature

| Source | Claim | Proposed application | Confidence |
|---|---|---|---|
| [Lin, equation 3.14](https://www.cise.ufl.edu/~anand/sp06/jensen-shannon.pdf) | Half the symmetric divergence in equation 3.14 gives equal-weight Jensen–Shannon divergence through a mixture. | Compare aligned predictive distributions using equal weights. | High for the definition. Identification power unknown. |
| [Guo et al.](https://proceedings.mlr.press/v70/guo17a.html) | Temperature scaling improved calibration in evaluated classifiers. | Fit a temperature to candidate logits and test calibration independently. | High for reported experiments. Transfer uncertain. |
| [Vaicenavicius et al.](https://proceedings.mlr.press/v89/vaicenavicius19a.html) | Calibration evaluation depends on the calibration property and estimator chosen. | Specify confidence targets and examine binning sensitivity. | High for methodological guidance. Product calibration unknown. |

## Proposed evidence collection

**Probability.** Require identical conditioning bytes, aligned token boundaries, compatible token spaces and comparable decoding settings. Match tokens by exact bytes, rejecting ambiguous mappings. Convert supplied log probabilities to probabilities only when normalized over the full vocabulary.

For shared returned support $S$, retain each probability and append $P(\mathrm{OTHER})=1-\sum_{t\in S}P(t)$, likewise for $Q$. Never assign zero to omitted tokens. Report shared token count, support Jaccard overlap, discarded returned mass and total OTHER mass per side. Pooling hides differences within OTHER.

With $M=(P+Q)/2$, compute normalized base-2 divergence

$$
JS=\tfrac12D_{KL,2}(P\|M)+\tfrac12D_{KL,2}(Q\|M)\in[0,1].
$$

Skip incomparable pairs and those failing predeclared overlap, retained-mass or informativeness thresholds.

**Behaviour.** Compare repeated answer frequencies and response changes under matched prompt perturbations. Keep empirical frequencies separate from supplied probabilities. Similarity cannot establish fine-tuning, distillation, abliteration or checkpoint identity. Refusal differences may reflect surrounding instructions.

**Performance.** Compare task accuracy, first-token latency and throughput under matched workloads. Randomize order and record network conditions, batching, caching, load, hardware and output length. Treat uncontrolled timing as inconclusive.

## Proposed validation

One evaluation unit is an independently collected, labelled model-session probe bundle. Keep related sessions, prompt variants and repeated trials together on one side of each split. Hold out entire checkpoint lineages when evaluating transfer. Reserve entire unseen models as unknown controls.

Predeclare uniform tokenizer-only probabilities across tied candidates and deterministic tie-breaking. Fit weights, calibration and abstention thresholds exclusively within training folds. Freeze before testing.

For each signal and their combination, report held-out accuracy counting abstentions as incorrect, coverage, accepted-only accuracy and unknown false acceptance. Before abstention, evaluate top-label confidence against correctness using reliability bins with counts, expected calibration error and binary Brier score.

Report grouped bootstrap intervals, independent group counts and sensitivity to binning. With sparse observations, flag unstable estimates and withhold confidence claims pending independent verification.

See [attribution evidence](attribution.md) for what these signals can and cannot establish.
