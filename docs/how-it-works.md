# How it works

The counts panel compares a service’s prompt token counts with stored reference counts. It can narrow the field to a group of checkpoints that share a tokenizer. Several checkpoints can produce identical counts, so even a strong match does not establish which checkpoint served the requests.

## Probe and compare counts

The standard run makes 13 requests, one baseline and twelve probes. Each request uses the same chat template. The local script reads `usage.prompt_tokens` from each response. The matcher subtracts the baseline count from each probe count. This removes the template’s contribution when it adds a constant number of tokens.

```mermaid
flowchart TD
    A[Send one baseline request] --> B[Send twelve probes with the same template]
    B --> C[Read usage.prompt_tokens for each response]
    C --> D[Subtract the baseline from each probe count]
    D --> E[Compare adjusted counts with each reference]
    E --> F[Rank by most exact matches]
    F --> G[Break ties by smaller total absolute error]
    G --> H[Report the result and any remaining ties]
```

The built-in catalog contains 27 groups and 50 reference sets. For each set, the [counts matcher](../site/matcher.mjs) counts exact matches and sums the absolute differences between observed and reference counts. The lead is the difference in exact matches between the top two results.

- **Strong** requires at least 11 of 12 exact matches and a lead of at least 3.
- **Likely** requires at least 9 exact matches if the strong criteria are unmet.
- **No good match** covers all other results.

[Adaptive probing](adaptive.md) makes at most 13 requests, including the baseline. It can stop early when bounds on the remaining probes settle the outcome. Replay follows the recorded probe order so you can check the stopping decision. For [local custom references](custom-references.md), compare results only over shared probe coverage.

Only the [local scripts](cli.md) contact the configured service. The browser needs no API key. Keep credentials local and review saved results before sharing them.

## Investigate tied checkpoints

Keep optional evidence separate from the count ranking. Use disjoint inputs for the different checks so the same observation does not count twice. None of these checks automatically breaks a count tie or converts a score into an identity probability.

```mermaid
flowchart TD
    A[Several checkpoints tie on counts] --> B[Inspect extended marker controls offline]
    A --> C[Check for a constant chat template offset]
    A --> D[Collect signals for the target and two references]
    D --> E{Can the operator attest compatibility?}
    E -->|No| F[Leave the comparison unresolved]
    E -->|Yes| G[Compare the three files offline]
    G --> H{Enough usable prefixes?}
    H -->|No| F
    H -->|Yes| I{Strict lead and at least six of eight block votes?}
    I -->|No| F
    I -->|Yes| J[Report a separate signal preference]
```

[Extended marker controls](extended.md) are for offline investigation only. The [chat template check](chat-templates.md) tests whether a constant offset explains differences across probes. A consistent offset supports template compatibility.

For a separate comparison, run `identify signals` on the target and each of two references. Each run makes 76 logical requests before retries. Review the collection conditions before attesting that all three runs are compatible. The `--compatible` flag tells the CLI you checked compatibility. Run the comparison offline with `identify match target.json a.json b.json --compatible`. The summary viewer accepts files up to 16 KiB.

The [signal matcher](../src/identify/signal_match.py) requires exact byte alignment across the runs for each of 64 prefixes. At least 32 prefixes must be usable. It gives equal weight to two measures of disagreement.

- The [probability measure](signals/probability.md) is the mean Jensen–Shannon divergence in bits across usable prefixes.
- The [behavioural measure](signals/behavioural.md) is the fraction of 12 checks that disagree.

[Timing](signals/performance.md) has zero weight. A reference needs a strictly lower combined score and at least six of eight block votes to earn a preference. Otherwise the comparison remains unresolved. See [evaluation](evaluation.md) for how to interpret the evidence.
