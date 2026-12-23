# Adaptive tokenizer identification

**Research status** — The verified synthetic reference profile establishes within-set separability. The [paired comparison](../docs/adaptive.md) measured 11 adaptive requests versus 13 fixed requests on average across six evaluation pairs. Both methods agreed with the expected group or abstention on those two checkpoints. General accuracy and savings remain open questions.

## Evidence and limits

Each observation is a difference in `usage.prompt_tokens` relative to a separate baseline measured with the same wrapper. The resulting count delta is compared with reference measurements for each group.

The [reference collection](../data/reference.json) gives the following aggregate profile.

| Reference property | Verified value |
|---|---:|
| Sources | 42 |
| Distinct groups | 27 |
| Available probes | 120 |
| Separate probe sets | 50 |
| Distinct slots per set | 12 |
| Distinct group vectors within every set | 27 |
| Within-set pair comparisons | 17,550 |
| Minimum pairwise Hamming distance | 3 |
| Exhaustive calls, including baseline | 13 |

Each set contains $\binom{27}{2}=351$ group pairs, giving $50\times351=17{,}550$ comparisons. Every pair differs in at least three slots within its set. Consequently, an unaltered reference vector uniquely matches its own group in every set.

The minimum distance also guarantees that a single altered coordinate leaves the original group strictly ahead on exact matches. With multiple alterations, that guarantee no longer follows from the minimum distance alone.

The synthetic reference profile establishes neither real-world identification accuracy nor request savings. Sources sharing a measurement signature cannot be distinguished using these measurements alone. An unseen source may also share a known signature.

## LLMmap versus information gain

| Property | LLMmap [1] | Proposed information-gain approach |
|---|---|---|
| Observable | Generated responses | Baseline-adjusted prompt-token counts |
| Identification | Learned fingerprints from response behavior | Ranking against reference count vectors |
| Probe selection | Fingerprinting queries developed for model discrimination | Recompute predicted measurement entropy after each observation |
| Unknown handling | Requires validation for the intended open-set setting | Explicit nine-match threshold and conservative stopping bounds |
| Data collection | Model interactions to collect generated responses | One baseline and up to twelve probe measurements |
| Local analysis | Learned response fingerprint analysis | Reference scoring and probe selection suitable for local computation |

Pasquini et al. [1] demonstrate fingerprinting through generated responses. Their study motivates investigating other observable behaviors. Its accuracy figures, query costs and experimental conclusions cannot be transferred to tokenizer-count identification.

## Scoring and exhaustive reference decision

Select one of the 50 sets and keep it fixed throughout a measurement session. Adaptive selection changes the order and potentially the number of observations within that set. It never combines slots from separate sets.

Let $O$ be the observed slots, $b$ the baseline count, $c_i$ the measured count and $r_{g,i}$ the reference delta for group $g$ at slot $i$.

The observed delta is

$$
x_i=c_i-b.
$$

For each group, compute the observed exact-match count and total absolute error.

$$
E_g=\sum_{i\in O}\mathbf{1}[x_i=r_{g,i}]
$$

$$
A_g=\sum_{i\in O}|x_i-r_{g,i}|
$$

Rank groups by the following criteria, in order.

1. Descending exact-match count $E_g$.
2. Ascending total absolute error $A_g$.
3. Original reference group order.

After all twelve observations, report the first-ranked group if it has at least nine exact matches. Otherwise, report unknown.

Original group order makes the decision deterministic. Groups tied on both exact matches and absolute error must remain visibly tied in the final report, even when reference order selects the reported group.

The nine-match threshold is a specified decision rule. Its suitability for real-world measurements requires separate validation.

## Conservative partial stopping

The adaptive procedure must return the same top group or unknown decision as exhaustive evaluation for every possible completion of the remaining measurements.

Let

$$
m=12-|O|
$$

be the number of remaining slots. Each group has a lower and upper bound on its final exact-match count.

$$
L_g=E_g,\qquad U_g=E_g+m.
$$

An observed exact match cannot be lost, and each remaining slot can add at most one exact match.

Apply the following decision rules in order.

| State | Condition |
|---|---|
| Complete | All twelve slots have been observed. Apply the exhaustive ranking and threshold, including both tie-breakers. |
| Unknown | Every group has $U_g<9$. |
| Matched | The current leader $a$ has $E_a\ge9$ and $E_a>U_g$ for every rival $g\ne a$. |
| Continue | Neither early stopping condition holds. Select another unused slot. |

The unknown condition is safe because no completion can bring any group to the acceptance threshold.

The matched condition is safe because the leader already meets the threshold and its current exact-match count strictly exceeds every rival's best possible final count. Future absolute errors and tie-breakers cannot reverse that lead.

Equality between the leader's observed count and a rival's upper bound is insufficient for early acceptance. The rival could still tie on exact matches and win through absolute error or reference order.

A single surviving group can still fail to reach nine exact matches. Its survival alone does not justify acceptance.

### Worked stopping examples

Suppose ten slots have been observed, leaving two unused.

| Group | Observed exact | Observed absolute error | Maximum final exact |
|---|---:|---:|---:|
| A | 9 | 2 | 11 |
| B | 6 | 7 | 8 |
| C | 5 | 9 | 7 |

Assume every other group also has an upper bound of at most eight. Group A already has nine exact matches and every rival can attain at most eight. The procedure can report A after eleven calls, including the baseline.

If B instead had seven observed exact matches, its upper bound would be nine. A further observation would be required because a final tie remains possible.

For an unknown case, suppose ten observations have been collected and the best observed exact count is six. Every group can attain at most $6+2=8$ matches. The procedure can report unknown immediately.

If the best observed count were seven and only one group could still reach nine, that group would need both remaining observations to match. The decision would remain unresolved.

These examples illustrate the stopping rules and do not estimate average request savings.

## Adaptive probe selection

When another observation is required, restrict the selection calculation to groups that can still reach the acceptance threshold and at least tie the best observed exact count.

Define

$$
B=\max_g E_g
$$

and the viable group set

$$
V=\{g:U_g\ge\max(9,B)\}.
$$

A group outside $V$ cannot reach nine exact matches or cannot catch the current best observed count. Such groups remain in the displayed ranking but do not contribute to probe selection.

This rule permits candidates with observed mismatches. Restricting selection to groups consistent with every observation would discard candidates that could still win under the exhaustive decision rule.

For each unused slot $p$, partition the viable groups by their predicted reference delta. Let

$$
n_{p,v}=|\{g\in V:r_{g,p}=v\}|,
\qquad N=|V|.
$$

Assign uniform weight to the viable groups. The predicted probability of delta $v$ is

$$
q_{p,v}=\frac{n_{p,v}}{N}.
$$

Select the unused slot maximizing Shannon entropy [2].

$$
H_p=-\sum_{v:n_{p,v}>0}q_{p,v}\log_2 q_{p,v}.
$$

For a fixed number of viable groups, maximizing entropy is equivalent to minimizing the product of each nonempty bucket size raised to its own size. Comparing these integer products avoids rounding errors, even when different histograms have identical entropy. Break equal-entropy ties by choosing the lowest unused slot index within the selected set.

When only one viable group remains, every unused slot has zero predicted entropy. The lowest unused slot is selected until a stopping condition is satisfied. Zero entropy alone is insufficient grounds to stop.

## Why bucket entropy equals expected information gain

Let $G$ denote a uniformly distributed viable group and $Y_p$ its predicted count delta at slot $p$. Under the deterministic reference model, knowing the group fixes the predicted delta.

$$
H(Y_p\mid G)=0.
$$

The mutual information between the group and the predicted observation is therefore

$$
\begin{aligned}
I(G;Y_p)
&=H(Y_p)-H(Y_p\mid G)\\
&=H(Y_p).
\end{aligned}
$$

The same quantity is the expected reduction in uncertainty about the group.

$$
I(G;Y_p)
=H(G)-\sum_v P(Y_p=v)H(G\mid Y_p=v).
$$

Under uniform weighting, the initial group entropy is $\log_2 N$. Observing a predicted bucket containing $n_{p,v}$ groups leaves conditional entropy $\log_2 n_{p,v}$. Substitution gives

$$
\begin{aligned}
IG(p)
&=\log_2 N-
\sum_v\frac{n_{p,v}}{N}\log_2 n_{p,v}\\
&=-\sum_v\frac{n_{p,v}}{N}
\log_2\frac{n_{p,v}}{N}\\
&=H_p.
\end{aligned}
$$

Maximizing predicted bucket entropy thus maximizes expected one-step uncertainty reduction under these assumptions.

The uniform distribution is a probe-selection assumption. It does not establish deployment frequencies or calibrated probabilities. When measurements differ from reference predictions, the scoring and stopping rules continue to apply, but the deterministic information-gain calculation may no longer describe the actual uncertainty reduction.

### Worked entropy example

Suppose four viable groups predict the following deltas at two unused slots.

| Group | Slot 2 | Slot 5 |
|---|---:|---:|
| A | 1 | 4 |
| B | 1 | 4 |
| C | 2 | 4 |
| D | 2 | 7 |

Slot 2 divides the groups into buckets of sizes two and two.

$$
H_2=-2\left(\frac12\log_2\frac12\right)=1
\text{ bit}.
$$

Slot 5 divides them into buckets of sizes three and one.

$$
H_5=-\frac34\log_2\frac34
-\frac14\log_2\frac14
\approx0.811\text{ bits}.
$$

Slot 2 is preferred. Starting from two bits of uncertainty, its predicted observation leaves one bit on average, compared with approximately 1.189 bits for slot 5.

If the observed delta at slot 2 is instead three, none of the four predictions matches. Each group records a mismatch and the corresponding absolute error. The procedure recomputes the bounds and viable set. An unexpected delta does not automatically imply unknown.

## Reporting and interpretation

The proposed decision has three possible states.

| State | Interpretation |
|---|---|
| Next | Additional evidence is required. Report the selected unused slot. |
| Matched | The top reference group is determined by the conservative bounds or complete exhaustive ranking. |
| Unknown | No group can reach nine exact matches, or the completed ranking falls below the threshold. |

Report the number of requests as the number of observed slots plus one baseline call. The exhaustive cost is thirteen calls.

For every group, retain its observed exact-match count, observed absolute error and maximum attainable exact-match count. Display the observed probe count alongside partial scores.

An early matched decision establishes the eventual top group under the specified decision rule. It does not establish the eventual ordering of all rivals, the leader's final exact-match count or its final absolute error. A partial result must remain clearly labeled as partial evidence.

Keep equal-score ties visible in the completed report. Distinguish deterministic selection by reference order from a measurement-based distinction between tied groups.

A reported group indicates compatibility with the reference decision rule. It cannot establish a particular model identity. No calibrated confidence percentages are supported by this evidence.

## Measurement validity

The procedure assumes a consistent wrapper, a separately measured baseline and one observation per selected slot. Observation order may vary.

Missing measurements remain unobserved. Missing reference values, duplicate observations, invalid slot indices, malformed counts and incomplete reference vectors are input errors. They must never be silently converted to zero or interpreted as evidence for an unknown group.

## Next checks

1. **Verify exhaustive equivalence.** Compare every early matched or unknown decision with exhaustive evaluation across reference vectors, perturbed measurements, threshold boundaries and tie cases.
2. **Evaluate every reference combination.** Simulate all $27\times50=1{,}350$ group-and-set combinations using their deterministic reference measurements.
3. **Compare probe ordering strategies.** Evaluate maximum entropy, original set order and seeded random ordering under identical stopping rules and request budgets.
4. **Measure request costs.** Record mean, median, worst-case and distribution of calls, including the baseline. Compare against the thirteen-call exhaustive cost.
5. **Assess robustness.** Test individual and combined count perturbations, baseline shifts, wrapper changes and observations absent from predicted buckets.
6. **Evaluate unknown handling.** Perform leave-one-group-out experiments and measure false matches, abstentions and unresolved ties using independently collected unseen signatures where available.
7. **Validate practical performance.** Collect repeated measurements under deployment conditions to assess count stability, group discrimination and the suitability of the nine-match threshold.

Actual probe preferences, adaptive request distributions, robustness and real-world identification performance remain empirical questions.

## References

1. Pasquini et al. [LLMmap: Fingerprinting For Large Language Models](https://www.usenix.org/conference/usenixsecurity25/presentation/pasquini). USENIX Security Symposium, 2025.
2. Shannon, C. E. [A Mathematical Theory of Communication](https://doi.org/10.1002/j.1538-7305.1948.tb01338.x). Bell System Technical Journal, 1948.
