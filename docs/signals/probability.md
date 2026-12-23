# Probability signal

When token counts leave several checkpoints tied, compare how much probability each assigns to the next token. You need a target and two known references that share a tokenizer. Start with the count comparison and leave the tie unresolved if you cannot verify compatibility.

## How the comparison works

The [confidence protocol](../../research/confidence-protocol.md) describes how to compare predictive distributions under controlled conditions. For each prefix, give every model identical conditioning bytes and verify that the prefix ends at the same token boundary. Match vocabulary entries by **exact token bytes**. For example, `2061` includes a leading space and `61` does not. Reject ambiguous mappings. Equal vocabulary sizes alone cannot establish compatibility.

Convert each natural log probability to a probability with `exp(logprob)` only if the values were normalized over the full vocabulary. Renormalizing the returned alternatives would erase information about how much probability lies outside the list.

### Censored mass and minimum coverage

For an illustrative pair of distributions, keep the tokens returned by both sides. Call this shared set $S$. On each side, put all remaining probability into one `OTHER` bucket.

$$
P(\mathrm{OTHER})=1-\sum_{t\in S}P(t)
$$

This bucket includes both unreported tokens and returned tokens absent from the other list. An omitted token has unknown probability. Assigning it zero can exaggerate differences.

In the actual [three-profile comparison](../../eval/matched.py), each prefix uses the intersection of all three token lists. This keeps the comparison against A and B on the same support. The shared entries must carry at least 1% of the probability on **each** side. A prefix with too little overlap is skipped for both comparisons. At least 32 of the 64 prefixes must qualify for the full comparison. Each voting block needs at least four of its eight prefixes.

### Jensen–Shannon divergence in bits

For aligned distributions $P$ and $Q$, including `OTHER`, let $M=(P+Q)/2$. The [equal-weight Jensen–Shannon method](../../research/confidence-protocol.md#literature) uses base-2 logarithms.

$$
JS(P,Q)=\tfrac12 D_{\mathrm{KL},2}(P\|M)
       +\tfrac12 D_{\mathrm{KL},2}(Q\|M)
$$

Scores range from 0 to 1 bit. Smaller values indicate closer distributions on the retained categories.

For example, suppose only `61` appears in both lists. Its probabilities are 0.75 and 0.25. The aligned rows are $(0.75,0.25)$ and $(0.25,0.75)$, with `OTHER` second. Their midpoint is $(0.5,0.5)$, giving about **0.189 bits**. A hypothetical minimum retained mass of 0.50 per side would exclude this pair because the second side retains only 0.25. Even identical scores can hide different predictions within `OTHER`.

## Chat profiles

`identify signals` sends each of the [64 fixed prefixes](../../eval/replication_prefixes.json) as a separate user message at temperature zero. It requests one output token with `logprobs` and `top_logprobs=5`. Each profile stores up to five alternatives per prefix as hexadecimal bytes and log probabilities. It also records 12 separate [behavior checks](../../eval/replication_questions.json).

Keep the profiles private. Hex encoding is reversible and alternative tokens can reveal text. Follow the [collection instructions](../cli.md#compare-signal-profiles) before running any requests.

Match chat rendering, system messages, normalization and decoding settings across all three endpoints. Hidden instructions, routing, caching, fine-tuning, hardware and quantization can affect predictions.

The [chat matcher](../../src/identify/signal_match.py) reports `used` for probability coverage. If no comparison is available, it returns `used=0` and null scores. It averages probability and behavior distances equally. A unique overall winner must also win at least six of eight consecutive eight-prefix blocks to appear in `nearest`. Each block reuses all 12 behavior checks.

Treat `nearest` as a comparison between the supplied references. The votes are neither independent trials nor a calibrated probability of checkpoint identity.
