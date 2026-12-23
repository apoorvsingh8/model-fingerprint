# Compare models and trace declared parents

Open the **Models** panel in the tokenizer playground. Compare two of 42 pinned models to see how their tokenizer vocabularies, wrapped token counts, and chat templates differ. Separate parent trees show the lineage each model card reports.

The panel is part of the opt-in static [playground](playground.md). Build it with `WITH_PLAYGROUND=1 ./build.sh`.

## Compare two models

1. On the identification page, open **Explore tokenizers and compare models**.
2. Select **Models**, then **Compare**. The first comparison shows Glimmer and Spark.
3. Choose one model in each selector and select **Compare** again.

The first time you select **Compare**, the panel loads four self-hosted JSON files. Opening the identification page alone does not fetch them.

| File | Size in bytes |
| --- | ---: |
| `lineage.json` | 11,375 |
| `vocabulary.json` | 21,656 |
| `reference.json` | 19,208 |
| `template-reference.json` | 20,833 |

Once all four files have loaded, you can keep comparing models offline while the page stays open. Comparisons run in your browser using the bundled data. The panel does not send your selections or identification text to a model endpoint. Reloading the page offline may require cached files.

## Read the results

### Vocabulary overlap

The comparison covers 39 byte-pair encoding (BPE) dictionaries and all 741 distinct pairs among them. If a dictionary or pair is missing, overlap is **unknown**. A missing result does not mean zero overlap.

- **Shared strings** counts distinct base vocabulary strings present in both dictionaries, regardless of token ID.
- **Same IDs** counts shared strings assigned the same numeric token ID in both dictionaries.
- **Jaccard similarity** divides the number of shared base strings by the number of distinct base strings in either dictionary. A score of 100% means the string sets match. IDs can still differ.
- **Added literals** are counted separately. An added string can also appear in the base vocabulary, so summing the two counts can double-count strings.

### Wrapped token counts

For each of 120 examples, the comparison subtracts the token count of the empty wrapper from the count of the wrapper containing the example. It then compares those baseline-subtracted counts across the two models.

The panel shows up to five examples with the largest absolute differences between the models’ count deltas. These examples help locate disagreements. Equal counts can still come from different token strings or IDs.

### Chat templates

Chat-template counts come from offline runs of pinned template variants. The user-relative delta is the variant’s token count minus the user-only baseline count. A positive delta means the variant used more tokens. Tool-related variants measure the rendered template content. No tools are executed.

These counts describe the pinned variants. An endpoint may use a different template or add its own content.

### Lineage and model metadata

Each model has a separate parent tree built from `base_model` declarations in model cards. An unknown parent means the available declarations do not establish that part of the tree. An external parent can fall outside the 42 pinned models. If its revision is unspecified, the exact parent snapshot is unknown. See the [lineage notes](../research/lineage.md) for details.

Read context values as configured positions. They do not establish the context window an endpoint accepts. Treat feature signals as clues that require verification and license tags as metadata. Check the applicable license terms before relying on permission to use a model.

## Glimmer, Spark, and Llama 4 Scout

All three models share 200,000 base vocabulary strings at the same token IDs. Their added literals differ.

| Pair | Shared added strings | Wrapped count deltas that differ |
| --- | ---: | ---: |
| Glimmer and Spark | 15 | 0 of 120 |
| Glimmer and Llama 4 Scout | 9 | 0 of 120 |
| Spark and Llama 4 Scout | 9 | 0 of 120 |

The wrapped examples cannot distinguish these three models by count delta. Agreement on these measurements does not prove model identity, establish common ancestry, or predict identical behavior on other inputs.

## Implementation and evaluation

`site/model-panel.mjs` handles the panel, selectors, and on-demand data loading. `site/model-comparison.mjs` contains the comparison logic. See the [model comparison checks](../eval/results/2026-12-23-comparison.md) and [playground evaluation](../eval/results/2026-12-23-playground.md) for the recorded results.
