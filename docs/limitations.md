# Limitations of Model Fingerprint

A close match means the endpoint reported token counts consistent with a reference pattern on the probes you used. **A match cannot establish which model weights served your requests.** Report which references fit, which checks you used and what remains unresolved.

## Ambiguous results and shared tokenizers

The [token count comparison](../README.md#run-a-comparison) uses the [browser implementation](../site/) to score reported counts against a pinned collection. If A and B tie on every probe, report both as compatible. Their display order gives you no reason to favor A.

Two checkpoints can share a tokenizer and produce identical counts even when they predict different continuations. If you control two compatible references, the [probability signal](signals/probability.md) and its [comparison implementation](../eval/matched.py) can help distinguish their predictions. If the target scores closer to A, report that its predictions were closer to A’s than B’s on the qualifying prefixes. An unlisted checkpoint could be closer still. If too few prefixes qualify, leave the tie unresolved.

## No good match

If every reference differs from the observed counts, the nearest group may still be a poor fit. Check that you pasted the fields in their original order. Repeat the comparison with the same settings and compare the counts.

Suppose the same probes disagree with every reference on both runs. Report that the collection offered no good match under those conditions. An unlisted tokenizer or a difference in how the service counts prompt tokens could explain the result.

## Swapped chat templates

A service can change how it formats roles and messages while keeping the same weights and tokenizer. The [chat template guide](chat-templates.md) and [probe implementation](../site/template_probe.py) describe how to check conversation structure separately.

Suppose the endpoint exceeds a reference by three tokens for a single message and seven for a multi-turn exchange. The offset changes, so that format fails the constant-offset check. Report the mismatch. A template swap is one possible explanation. Several models can also use the same format.

## Distillation

A student model trained on a teacher’s outputs may favor similar continuations. If the student also shares the teacher’s tokenizer, both counts and predictions could resemble the teacher’s. Report the observed similarity. These checks cannot establish a training relationship or distinguish the teacher from every possible student.

## Routing and adversarial operators

A service may route requests to different models. If identical requests alternate between two counts, report the variation and keep the runs separate. The counts alone cannot tell you whether routing or a formatting change caused it. Stable counts can also hide routing between models that share a tokenizer.

An operator could recognize probes, route them separately or supply misleading usage counts. Treat the result as evidence about the responses you received. Verifying what serves ordinary traffic requires independent evidence.

## False positives

Even a unique match can be a false positive for model identity. If only A matches and B shares its tokenizer but is absent from the collection, B could produce the same result. Write “Only A matched among the references tested” and leave the serving model unidentified.
