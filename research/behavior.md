# Measuring response behavior with verifiable checks

## Evidence and confidence

**High confidence.** [IFEval](https://arxiv.org/abs/2311.07911) demonstrates the use of verifiable instruction-following criteria. [MGSM](https://arxiv.org/abs/2210.03057) uses translated grade-school mathematics problems to examine multilingual reasoning. [HumanEval](https://arxiv.org/abs/2107.03374) evaluates functional correctness through programming tests. [TruthfulQA](https://arxiv.org/abs/2109.07958) examines questions associated with common misconceptions.

**Moderate confidence in application.** [Dated Data](https://arxiv.org/abs/2403.12958) indicates that effective knowledge cutoffs can vary by topic. [SetPrint](https://arxiv.org/abs/2611.12950) motivates examining correspondence between response changes. Neither observation establishes that a small behavioral evaluation can identify a model or determine its training cutoff.

## Application

Use original prompts covering reasoning, code, multilingual ability, instruction following, JSON, knowledge, ambiguity, and consistency. Assign each item a predefined scoring rule and expected answer.

Exact matching compares stripped, Unicode-normalized text. Case folding accommodates capitalization differences. Structural JSON comparison preserves value types while ignoring object key order. Python expression comparison checks abstract syntax trees without executing code. Structural agreement alone cannot establish functional correctness.

Collect two responses per item under comparable conditions. Two repeats permit a basic agreement check while keeping collection costs low. Count observed answers, correct answers, missing answers, complete pairs, and identical normalized pairs separately for each category.

Report accuracy among observed answers and agreement among complete pairs. Leave rates undefined when their denominators are zero. Consistent answers can be incorrect, and distinct answers can both satisfy a structural rule.

## Limitations and next checks

Tiny samples produce unstable estimates. Two repeats cannot characterize a response distribution. Ambiguous prompts may admit multiple defensible answers, making fixed expectations misleading.

Keep category labels, prompts, scoring rules, and collection conditions comparable across evaluations. Review ambiguous items independently, test scoring against malformed and borderline responses, and expand sample sizes before drawing broader conclusions.

Knowledge answers provide topic-specific evidence. They imply no particular cutoff date.

This design uses no copied benchmark data, claims no benchmark equivalence, and reports no study results.
