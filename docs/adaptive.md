# Adaptive Python probes

Adaptive Python selects probes as it runs and can stop early when score bounds prove that the remaining probes cannot change the group decision. The rules can require more probes than the theoretical minimum. It uses at most 13 API requests, including the baseline.

Only test endpoints you have permission to use. Your provider may charge for each request.

## Run a probe set

1. Select **Generate probe set**, then **Adaptive Python**.
2. Save the generated script locally as `adaptive.py`.
3. Set `BASE_URL` to your API base URL ending in `/v1` and `MODEL` to the model name accepted by your endpoint. Use HTTPS. HTTP is allowed only for a literal loopback IP address, such as `http://127.0.0.1:8000/v1`. The hostname `localhost` does not qualify.
4. Set `API_KEY` in your environment or leave it unset and enter the key at the hidden prompt.
5. Run the script locally with `python3 adaptive.py`.
6. Copy the original single `IDENTIFY v2` line from the script output and paste it into **Compare counts**. Keep the probe fields in their original order and select **Identify tokenizer**.

The script sends the baseline request first, waits 3.5 seconds between calls, and makes no automatic retries. If a run fails before producing a complete report, start a fresh run. Keep counts from different runs separate.

The **Bash** and **Python** options still produce `IDENTIFY v1` reports. Both use a fixed sequence of 13 requests, with the baseline first and all 12 probes afterward. For manual JSON, select Bash or Python, expand **Use your own client** and follow the same 13-request sequence.

## How probes are selected

For each observed probe, the planner subtracts the baseline token count from the probe token count. It compares that delta with each reference group’s expected delta for the same probe.

A group needs at least 9 exact matches across 12 probes. After each observation, the planner calculates each group’s highest possible final score by adding the number of unobserved probes to its current exact matches.

- **Unknown** means no group can still reach 9 exact matches.
- **Early match** means the leader has at least 9 exact matches and already exceeds every rival’s highest possible final score.
- **Continue** means the decision is still open. The planner considers groups that can reach both the threshold and the leader’s current exact score. It selects the unused probe with the highest entropy across those groups’ expected deltas. Equal entropy favors the lowest probe slot. See the [selection rule and stopping proof](../research/adaptive.md).

If all 12 probes are observed and the threshold is met, the group with the most exact matches wins. Lower total absolute error breaks ties. If groups remain tied, the report lists them and uses the first in reference order for probe comparisons.

## Report replay

The report contains the reference version and set index, the baseline count, and the observed probe counts in request order. Probe labels `p01` through `p12` identify slots in the set. Their order can vary with earlier observations.

The parser replays the planner from the baseline using the recorded counts. It checks the reference version and set index, verifies each requested slot, and requires the report to end exactly when the planner reaches a decision. It rejects duplicate, out-of-order, missing, or extra observations. Counts must be whole numbers from 0 through 1,000,000,000 without leading zeros.

Replay makes no API calls. It verifies that the sequence and stopping point follow the planner’s rules. It cannot verify where the counts came from or whether the endpoint returned them accurately.

## Read the evidence

The request count includes the baseline. The table shows the first five candidates and any other tied winners. A **partial** table means the planner reached a decision with fewer than 12 observed probes. Unobserved probes count toward the upper bound only.

| Table value | Meaning |
| --- | --- |
| Exact matches | Observed deltas equal to the group’s expected deltas |
| Total absolute error | Sum of the absolute differences between observed and expected deltas |
| Upper bound | Exact matches plus the number of unobserved probes |

For a match, each observed probe shows whether its delta agrees or conflicts with the selected group’s expected delta. For an unknown result, the threshold signal shows the highest score still possible. The report also records how many probes remain unobserved.

Added-token configuration, chat template, and model behavior are marked **unavailable** because the probes do not measure them. Scores are counts, without confidence percentages. A match supports a reference group only. Listed repositories are examples associated with that group. The individual model remains undetermined.

## Measured request counts

The comparison used probe set index `4` and four previously used, pinned checkpoints. Each split included one checkpoint from a represented group and one from a group absent from the reference. Each checkpoint had three paired repeats. The adaptive and fixed runs in each pair made separate API calls.

| Split | Checkpoints | Paired runs | Adaptive requests | Fixed requests |
| --- | --- | ---: | ---: | ---: |
| Development | Pythia 410M and Salamandra 2B Instruct | 6 | 60 | 78 |
| Evaluation | Qwen2.5 1.5B Instruct and Phi 1.5 | 6 | 66 | 78 |
| **Total** | **4 checkpoints** | **12** | **126** | **156** |

Adaptive runs averaged **10.5 requests** per run, compared with **13** for fixed runs. Across all 12 pairs, both methods agreed and returned the expected group for represented checkpoints or abstained with `unknown` for absent groups.

Repeated runs on the same checkpoints are not independent evidence. These measurements cover four previously used checkpoints and one probe set. They do not establish how often the planner will stop early or return the expected decision on other checkpoints or sets.
