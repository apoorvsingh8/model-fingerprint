# Attribution within shared tokenizer groups

A tokenizer match narrows the candidate pool. Models sharing that tokenizer may differ in output probabilities, behaviour and task performance. The [profile checks](../eval/results/2026-12-23-profiles.md) establish scoring consistency but leave real-world attribution accuracy unknown.

## Primary evidence

| Source | Claim | Application | Confidence |
|---|---|---|---|
| [LLMmap, USENIX Security 2025](https://www.usenix.org/conference/usenixsecurity25/presentation/pasquini) | Crafted queries elicit responses useful for model fingerprinting. | Compare response patterns across candidates sharing a tokenizer. | High for the published approach. Transfer to unseen deployments remains uncertain. |
| [SetPrint, preprint](https://arxiv.org/abs/2611.12950) | Compares within-set relations and between-set correspondence of response changes under query perturbations to investigate derivation. | Test whether candidates exhibit similar patterns of behavioural change. | Moderate for derivation evidence. Exact checkpoint identity remains unresolved. |
| [Bruckner, preprint](https://arxiv.org/abs/2607.10252) | Compares empirical one-word answer distributions using Jensen–Shannon divergence. | Estimate distributions from repeated samples. Evaluate provider-supplied log probabilities separately. | Moderate for sampled distributions. Equivalence to supplied log probabilities is unestablished. |
| [LoRA](https://arxiv.org/abs/2106.09685) | Trainable low-rank adapters modify behaviour while base weights remain frozen. | Include adapter variants when testing attribution. | High for the mechanism. Behaviour alone provides weak evidence of adapter use. |
| [Knowledge distillation](https://arxiv.org/abs/1503.02531) | Training can transfer knowledge from a teacher to a student. | Include teacher–student pairs to measure attribution errors caused by behavioural similarity. | High for knowledge transfer. Similarity alone cannot establish ancestry. |
| [Arditi et al., NeurIPS 2024](https://proceedings.neurips.cc/paper_files/paper/2024/hash/f545448535dfde4f9786555403ab7c49-Abstract-Conference.html) | Studied a refusal-related direction in 13 open chat models. | Treat refusal patterns as supplementary behavioural evidence. | High within the studied models. Refusal changes alone cannot establish abliteration. |

## Next checks

- Collect repeated observations from known candidates under matched decoding settings. Vary system instructions and serving configurations to estimate confounding effects.
- Compare probability and behavioural evidence with performance profiles across held-out reasoning, coding and language tasks. Measure each signal’s incremental contribution. Treat latency and throughput as deployment-sensitive.
- Fit confidence estimates using validation folds inside the training split. On held-out deployments, compare predicted confidence with observed correctness by confidence band. Report sample counts, uncertainty intervals, false matches and abstention rates, including unseen models.
- Report tokenizer group, candidate identity and possible derivation separately. Leave fine-tuning method, distillation history and abliteration unknown without independent provenance evidence.
