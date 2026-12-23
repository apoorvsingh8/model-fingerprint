# Ox Alpha and the limits of a perfect count match

## Question

How narrowly can token-count differences identify Ox Alpha’s tokenizer, and what would a match establish in our comparison?

## Method

This review compares the published study, its two follow-up records and the provider’s release announcement. We did not rerun the endpoint measurements. The study compared changes in token counts between paired inputs across candidate tokenizers. Subtraction cancels a constant overhead, but tokens can span the boundary between a template and an input. Keep the template fixed and preserve the exact text at each join.

## Findings

Joseph W. Elstner reported that Ox Alpha matched GLM-4.5 on 84 of 95 count differences. The best non-GLM candidate matched 46. The [August 23 follow-up](https://github.com/iSimplifyMe/tokenizer-fingerprint/blob/main/results/glm5_followup.json) recorded 95 of 95 matches for the GLM-5.2 tokenizer, with zero mean absolute error.

The [second battery](https://github.com/iSimplifyMe/tokenizer-fingerprint/blob/main/results/battery2.json) corrected the initial interpretation of four divergences. The study attributed them to how the three stacks handled literal strings. All three agreed on 25 ordinary inputs.

[Z.ai’s August 26 release announcement](https://z.ai/blog/glm-5.3-flash) identifies Ox Alpha as the anonymous preview of **GLM-5.3-Flash**. The GLM-5.2 tokenizer matched all 95 count differences in the main comparison. The separate special-token test in the same follow-up matched 23 of 25 under the assumed escaping policy. Naming the exact checkpoint from that match alone would have been a mistake.

## Implications here

In [our comparison](../eval/results/2026-12-23-comparison.md), 19 of 861 model pairs tied across all 120 reference deltas. Ties included Glimmer, Spark, and Scout. Consult the [lineage notes](lineage.md) before interpreting those ties.

For the next comparison, pin each tokenizer revision and the exact probe text so the results can be repeated. List the candidates tested and flag missing close relatives. Adding GLM-5.2 changed the strongest observed match in the Ox Alpha study.

Report the template and concatenation boundaries separately from the policy for treating special-token strings as literal text. Test tied candidates on fresh boundary-sensitive inputs and score literal cases separately.

## Limitations

A finite match establishes agreement on the tested differences. It cannot establish the operator, model weights, or equality of the entire vocabulary. Untested candidates may match equally well.

## Confidence

The provider’s announcement supports the identity of this specific preview. The count measurements are author-reported and the corrections are documented in the study repository. A single case cannot establish how often attribution succeeds across providers.

## Linked sources

Joseph W. Elstner, [The Tokenizer Is a Fingerprint](https://isimplifyme.com/whitepapers/the-tokenizer-is-a-fingerprint), published August 22, 2026, updated August 31, 2026. [Archived publication](https://doi.org/10.5281/zenodo.24047881) · [Study repository](https://github.com/iSimplifyMe/tokenizer-fingerprint)
