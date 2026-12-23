# Model Fingerprint research

Model Fingerprint uses a tokenizer match to narrow the candidate set. Models that share a tokenizer can still differ in their output probabilities, response behavior, and task performance. The [profile checks from December 23, 2026](../eval/results/2026-12-23-profiles.md) establish scoring consistency. Real-world attribution accuracy remains unknown.

## Prior work on model attribution

[LLMmap](https://www.usenix.org/conference/usenixsecurity25/presentation/pasquini) uses crafted queries to elicit responses useful for fingerprinting. [SetPrint](https://arxiv.org/abs/2611.12950) investigates model derivation by comparing how responses change under query perturbations. [Bruckner](https://arxiv.org/abs/2607.10252) compares distributions of repeated one-word answers using Jensen–Shannon divergence.

Model Fingerprint’s [attribution research](../research/attribution.md) asks how much each signal adds **after candidates already share a tokenizer**. The proposed evaluation would compare response patterns, probability distributions, and performance on held-out tasks. It would also vary system instructions and serving configurations to measure how much they affect attribution.

Behavioral similarity leaves several explanations open. [LoRA](https://arxiv.org/abs/2106.09685) can change behavior while keeping base weights frozen. [Knowledge distillation](https://arxiv.org/abs/1503.02531) can transfer knowledge from a teacher to a student. [Arditi et al.](https://proceedings.neurips.cc/paper_files/paper/2024/hash/f545448535dfde4f9786555403ab7c49-Abstract-Conference.html) studied a refusal-related direction in 13 open chat models. Similar answers alone cannot establish ancestry or checkpoint identity, and changes in refusal behavior alone cannot establish that a model was modified to suppress refusals.

## Comparing evidence

### Response behavior

The [behavioral evaluation notes](../research/behavior.md) draw on [IFEval](https://arxiv.org/abs/2311.07911) for verifiable instructions, [MGSM](https://arxiv.org/abs/2210.03057) for multilingual reasoning, [HumanEval](https://arxiv.org/abs/2107.03374) for programming tests, and [TruthfulQA](https://arxiv.org/abs/2109.07958) for common misconceptions.

The proposed checks use original prompts with predefined answers and scoring rules. For example, a JSON check accepts reordered object keys but distinguishes `1` from `"1"`. A Python expression check compares syntax trees without executing code, so it cannot establish functional correctness.

Collect two responses per item and report correctness among observed answers separately from agreement among complete pairs. Two identical wrong answers count as agreement. Leave either rate undefined when its denominator is zero. Two repeats provide only a basic consistency check. Knowledge questions also warrant caution because [Dated Data](https://arxiv.org/abs/2403.12958) found that effective knowledge cutoffs can vary by topic.

### Output probabilities and confidence

The [confidence protocol](../research/confidence-protocol.md) proposes using [equal-weight Jensen–Shannon divergence](https://www.cise.ufl.edu/~anand/sp06/jensen-shannon.pdf) to compare predictive distributions. Keep sampled answer frequencies separate from provider-supplied probabilities. Their equivalence is unestablished.

Compare supplied probabilities only when conditioning bytes match, token boundaries align, token mappings are unambiguous, and decoding settings are comparable. For log probabilities normalized over the full vocabulary, retain tokens returned by both sources and pool the remaining mass into `OTHER` on each side. For example, if shared tokens account for 0.85 of one distribution, its `OTHER` mass is 0.15. Pooling hides differences among omitted tokens.

The [local replication](../eval/results/2026-12-23-replication.md) tested a restricted version of this idea. The [chat comparison](cli.md#compare-signal-profiles) remains uncalibrated. [Guo et al.](https://proceedings.mlr.press/v70/guo17a.html) found that temperature scaling improved calibration in the classifiers they evaluated. [Vaicenavicius et al.](https://proceedings.mlr.press/v89/vaicenavicius19a.html) explain how calibration assessment depends on the property and estimator chosen. Contributors should specify what confidence predicts and test calibration independently before reporting a product confidence estimate.

### Chat templates

The [proposed chat-template study](../research/templates.md) holds the model and tokenizer fixed while varying the conversation structure. For example, compare reported prompt token usage for a single user message with usage after adding a system message or tool definitions.

Both [llama.cpp](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md) and [vLLM](https://docs.vllm.ai/en/latest/serving/openai_compatible_server/) document template overrides. Verify which requests each tested build accepts and what its usage counter includes. A matching pattern supports compatibility with a tested configuration. It cannot uniquely identify the engine, model, or template. The [subsequent four-checkpoint comparison](../eval/results/2026-12-23-templates.md) reports controlled measurements separately from the public catalog.
