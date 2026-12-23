# Comparing pinned models · December 23, 2026

The catalog contains 42 model revisions, or 861 distinct pairs. We checked both directions for every pair to catch ordering errors in the displayed counts and examples.

| Check | Result |
| --- | ---: |
| Directed comparisons checked | 1,722 |
| Pairs with matching counts on all 120 probes, counting each pair once | 19 |
| Pairs with base vocabulary and added string measurements | 741 |
| Pairs without comparable vocabulary data | 120 |
| Model cards with a declared parent | 17 |

For each direction, we independently recomputed how many entries differed in the two 120-element reference vectors and selected up to five examples with the largest absolute differences. Ties follow probe order. The JavaScript comparisons agreed with the independent calculation for every pair, including left and right example values. We checked the overlap fields against the recorded pair rows and matched template rows by repository and revision. The [lineage study](../../research/lineage.md) describes the pinned sources and what these measurements can establish.

The vectors measure a wrapped text input relative to an empty wrapper. The 19 ties apply to this catalog and these probes. They do not estimate the frequency of indistinguishable models in deployed services.

## Browser checks

Chrome loaded the explorer without fetching any JSON or tokenizer profiles. The first model comparison fetched four JSON files totaling 73,072 bytes before transport compression. The reference vectors accounted for 19,208 bytes, model metadata for 11,375, vocabulary data for 21,656 and template measurements for 20,833. The [tokenizer playground](2026-12-23-playground.md) has its own optional downloads.

With the network disabled, switching from Glimmer and Spark to Glimmer and Llama 4 Scout changed the shared added string count from 15 to 9. Both pairs shared 200,000 base entries at identical IDs. Selecting the same model twice cleared the previous comparison. Light and dark layouts passed at 320 and 1,280 pixels under a same-origin content security policy.

The identification page waited for user interaction before fetching its reference. It generated and restored probe sets offline after loading, and a simulated failed download succeeded on explicit retry. The guide loaded the reference when the interactive example or model directory came into view. Filtering and changing scenarios continued to work offline.
