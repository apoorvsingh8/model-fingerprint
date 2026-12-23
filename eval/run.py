"""Offline tokenizer evaluation. Run `python3 eval/run.py --help`.

Use replication-study for the separate equal-weight replication.
Use paired-study to replay the dated same-tokenizer study from measured distances.
Use freeze-verified PLAN REFERENCE MANIFEST SOURCE_MANIFEST CONTROLLED_REPORT
for actual collection. See docs/evaluation.md for required provenance.
For synthetic fixtures, freeze PLAN REFERENCE MANIFEST prints the SHA-256 to pin before collection.
PLAN is a list of cases with alias, checkpoint, split (tune/blind), truth
(group name or null), set (12 probe indices), and controls model_id, system,
quantization, template, repeat, sampling. Use opaque lookup IDs for model_id,
system and template. Keep their private lookup offline. Repeat is a nonnegative
integer. Sampling is a nonempty object of positive finite numeric parameters,
with zero also allowed for temperature.

REFERENCE has groups [{name, values, ...}], probes, prefix, suffix, and sets
(a list of index lists or an object mapping set names to index lists).

Collect each baseline prefix+suffix and each of the 12 prefix+probe+suffix
messages in a fresh conversation. Record usage.prompt_tokens in that order.
replay MANIFEST PIN REFERENCE SPLIT PREDICTIONS OUTPUT reads one JSONL row per
alias with counts (13 integers), requests (total attempts including retries),
and optional signals {name: [ranked group names]}. Every case in a replay must
provide the same signals. An explicit empty ranking means abstention.

Optional confidence maps signal names to probabilities that their final top-1
decisions, including abstention, are correct. Omit unavailable probabilities.
Fix calibrators, reference groups, auxiliary predictors and thresholds before
blind collection. Combined uses reciprocal rank fusion over non-abstaining
signals. Keep ground truth with the evaluator and prompts and keys out of rows.
"""
import argparse
import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, "repeated JSON key")
        obj[key] = value
    return obj


def finite_float(token):
    value = float(token)
    require(math.isfinite(value), "nonfinite JSON number")
    return value


def parse(data):
    return json.loads(data, object_pairs_hook=unique_object,
                      parse_float=finite_float, parse_constant=finite_float)


def read(path):
    return parse(Path(path).read_bytes())


def identifier(value):
    return isinstance(value, str) and re.fullmatch(
        r"[A-Za-z0-9_-]{1,64}", value) is not None


def validate_controls(case):
    for field in ("model_id", "system", "template"):
        require(identifier(case.get(field)), f"expected opaque {field} ID")
    quantization = case.get("quantization")
    require(isinstance(quantization, str) and quantization.strip(),
            "invalid quantization")
    repeat = case.get("repeat")
    require(type(repeat) is int and repeat >= 0, "invalid repeat")
    sampling = case.get("sampling")
    require(isinstance(sampling, dict) and sampling, "invalid sampling")
    for key, value in sampling.items():
        require(isinstance(key, str) and key.strip(), "invalid sampling key")
        require(type(value) is int or type(value) is float and math.isfinite(value),
                "invalid sampling value")
        require(value > 0 or key == "temperature" and value == 0,
                "invalid sampling value")


def validate(cases, ref):
    require(isinstance(cases, list) and isinstance(ref, dict), "invalid inputs")
    probes = ref.get("probes")
    require(isinstance(probes, list) and all(isinstance(p, str) for p in probes)
            and all(isinstance(ref.get(k), str) for k in ("prefix", "suffix")),
            "invalid probes or framing")
    groups = ref.get("groups")
    require(isinstance(groups, list) and len(groups) >= 2, "invalid groups")
    names = set()
    for group in groups:
        require(isinstance(group, dict), "invalid group")
        name = group.get("name")
        require(isinstance(name, str) and name.strip() and name not in names,
                "invalid or duplicate group")
        names.add(name)
        values = group.get("values")
        require(isinstance(values, list) and len(values) == len(probes)
                and all(type(v) is int for v in values), "invalid reference")
    sets = ref.get("sets")
    sets = list(sets.values()) if isinstance(sets, dict) else sets
    require(isinstance(sets, list), "invalid reference sets")
    valid_sets = set()
    for indices in sets:
        require(isinstance(indices, list) and len(indices) == 12
                and all(type(i) is int and 0 <= i < len(probes) for i in indices)
                and len(set(indices)) == 12, "invalid reference set")
        valid_sets.add(tuple(indices))

    aliases, checkpoints = set(), {}
    for case in cases:
        require(isinstance(case, dict), "invalid case")
        alias, checkpoint, split = case["alias"], case["checkpoint"], case["split"]
        require(identifier(alias) and alias not in aliases, "invalid or duplicate alias")
        aliases.add(alias)
        require(isinstance(checkpoint, str) and checkpoint.strip()
                and split in ("tune", "blind"), "invalid checkpoint or split")
        truth = case["truth"]
        require(truth is None or isinstance(truth, str) and truth in names,
                "invalid truth")
        require(checkpoints.setdefault(checkpoint, (split, truth)) == (split, truth),
                "checkpoint leakage or inconsistent truth")
        idx = case["set"]
        require(isinstance(idx, list) and len(idx) == 12
                and all(type(i) is int for i in idx) and tuple(idx) in valid_sets,
                "invalid probe set")
        validate_controls(case)
    for split in ("tune", "blind"):
        labels = [c["truth"] for c in cases if c["split"] == split]
        require(None in labels and any(x is not None for x in labels),
                "each split needs known and unknown cases")


def _write_freeze(manifest, payload):
    data = json.dumps(payload, sort_keys=True, allow_nan=False).encode()
    with Path(manifest).open("xb") as out:
        out.write(data)
    return digest(data)


def freeze(plan, reference, manifest):
    raw = Path(reference).read_bytes()
    cases = read(plan)
    validate(cases, parse(raw))
    return _write_freeze(manifest, {
        "version": 1,
        "reference_sha256": digest(raw),
        "cases": cases,
    })


def _repo_name(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*/[A-Za-z0-9_-][A-Za-z0-9_.-]*", value))


def _validate_source_pins(document):
    sources = document.get("sources") if isinstance(document, dict) else document
    require(isinstance(sources, list) and sources, "expected lab sources")
    repos = set()
    for source in sources:
        require(isinstance(source, dict), "invalid lab source")
        repo = source.get("repo")
        require(_repo_name(repo) and repo not in repos,
                "invalid or duplicate source repo")
        revision = source.get("revision")
        require(isinstance(revision, str)
                and re.fullmatch(r"[0-9a-fA-F]{40}", revision),
                "expected pinned source commit")
        files = source.get("files")
        require(isinstance(files, dict) and files, "missing source file pins")
        for name, checksum in files.items():
            require(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9_./-]+", name)
                    and all(part not in ("", ".", "..") for part in name.split("/")),
                    "invalid source file path")
            require(isinstance(checksum, str)
                    and re.fullmatch(r"[0-9a-fA-F]{64}", checksum),
                    "invalid source file SHA256")
        repos.add(repo)
    return repos


def _validate_controlled_reference(report, ref, reference_sha256):
    require(isinstance(report, dict), "invalid controlled report")
    matched = False
    if "reference_sha256" in report:
        require(report["reference_sha256"] == reference_sha256,
                "controlled report reference SHA256 mismatch")
        matched = True
    if "reference_revision" in report or "version" in ref:
        revision = ref.get("version")
        require(isinstance(revision, str) and revision.strip()
                and report.get("reference_revision", report.get("revision")) == revision,
                "controlled report reference revision mismatch")
        matched = True
    require(matched, "controlled report lacks reference binding")


def _validate_verified_cases(cases, ref, source_repos):
    group_repos = {}
    for group in ref["groups"]:
        members = group.get("models")
        require(isinstance(members, list) and members, "missing reference members")
        repos = [member.get("repo") if isinstance(member, dict) else member
                 for member in members]
        require(all(_repo_name(repo) for repo in repos)
                and len(set(repos)) == len(repos), "invalid reference members")
        group_repos[group["name"]] = sorted(repos)

    source_splits = {}
    labels = {name.casefold() for name in group_repos}
    for case in cases:
        require(case["alias"].casefold() not in labels, "alias exposes a reference label")
        repo = case.get("source_repo")
        require(_repo_name(repo) and repo in source_repos, "unregistered source repo")
        require(source_splits.setdefault(repo, (case["split"], case["checkpoint"])) == (case["split"], case["checkpoint"]),
                "source repo crosses splits or checkpoints")
        indices = case.get("compatible_members")
        require(isinstance(indices, list) and all(type(i) is int for i in indices)
                and len(set(indices)) == len(indices), "invalid compatible members")
        truth = case["truth"]
        if truth is None:
            require(not indices, "unknown truth has compatible members")
        else:
            members = group_repos[truth]
            require(indices and all(0 <= i < len(members) for i in indices),
                    "missing or out-of-range compatible member")


def freeze_verified(plan, reference, manifest, source_manifest, controlled_report):
    from lineage import audit

    reference_raw = Path(reference).read_bytes()
    sources_raw = Path(source_manifest).read_bytes()
    report_raw = Path(controlled_report).read_bytes()
    reference_sha256 = digest(reference_raw)
    ref = parse(reference_raw)
    cases = read(plan)
    validate(cases, ref)
    _validate_controlled_reference(parse(report_raw), ref, reference_sha256)
    source_repos = _validate_source_pins(parse(sources_raw))
    _validate_verified_cases(cases, ref, source_repos)
    counts = audit(cases)
    return _write_freeze(manifest, {
        "version": 2,
        "reference_sha256": reference_sha256,
        "source_manifest_sha256": digest(sources_raw),
        "controlled_report_sha256": digest(report_raw),
        "lineage_audit": counts,
        "cases": cases,
    })


def tokenizer(counts, idx, groups):
    require(isinstance(counts, (list, tuple)) and len(counts) == 13
            and all(type(n) is int and n >= 0 for n in counts), "invalid counts")
    scores = []
    for group in groups:
        errors = [abs(n - counts[0] - group["values"][i])
                  for n, i in zip(counts[1:], idx)]
        scores.append((-errors.count(0), sum(errors), group["name"]))
    scores.sort(key=lambda score: score[:2])
    exact = -scores[0][0]
    level = ("strong" if exact >= 11 and scores[1][0] + exact >= 3 else
             "likely" if exact >= 9 else "unknown")
    return ([s[2] for s in scores] if level != "unknown" else []), level


def probability(value):
    return type(value) in (float, int) and 0 <= value <= 1


def metrics(rows):
    n = len(rows)
    unknown = sum(y is None for y, _, _ in rows)
    correct = [(r[0] if r else None) == y for y, r, _ in rows]
    bins = [[] for _ in range(10)]
    for hit, (_, _, p) in zip(correct, rows):
        if p is not None:
            require(probability(p), "invalid confidence")
            bins[min(9, int(p * 10))].append(hit - p)
    calibrated = sum(map(len, bins))
    return dict(cases=n, top1=sum(correct)/n,
                top3=sum(y in r[:3] if r else y is None for y, r, _ in rows)/n,
                abstention=sum(not r for _, r, _ in rows)/n,
                unknown_correctness=sum(y is None and not r for y, r, _ in rows)/unknown,
                calibrated_cases=calibrated,
                ece=sum(abs(sum(b)) for b in bins)/calibrated if calibrated else None)


def replay(manifest, pin, reference, split, predictions, output):
    raw = Path(manifest).read_bytes()
    require(digest(raw) == pin, "manifest checksum mismatch")
    frozen = parse(raw)
    raw = Path(reference).read_bytes()
    reference_sha256 = digest(raw)
    require(reference_sha256 == frozen["reference_sha256"], "reference checksum mismatch")
    ref = parse(raw)
    validate(frozen["cases"], ref)
    cases = {c["alias"]: c for c in frozen["cases"] if c["split"] == split}
    require(cases, "invalid split")
    case_count = len(cases)
    names = {g["name"]: i for i, g in enumerate(ref["groups"])}
    data = Path(predictions).read_bytes()
    rows, total, schema = {}, 0, None
    levels = dict(strong=0, likely=0, unknown=0)
    for line in data.splitlines():
        row = parse(line)
        require(isinstance(row, dict) and identifier(row.get("alias"))
                and row["alias"] in cases, "unexpected or repeated case")
        c = cases.pop(row["alias"])
        signals = row.get("signals", {})
        require(isinstance(signals, dict)
                and all(re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", key) for key in signals)
                and not {"tokenizer", "combined"} & signals.keys(), "invalid signal name")
        require(schema is None or schema == set(signals), "inconsistent signal coverage")
        schema = set(signals)
        for ranking in signals.values():
            require(isinstance(ranking, list)
                    and all(isinstance(name, str) and name in names for name in ranking)
                    and len(set(ranking)) == len(ranking), "invalid ranking")
        signals["tokenizer"], level = tokenizer(row.get("counts"), c["set"], ref["groups"])
        levels[level] += 1
        votes = {}
        for signal in sorted(signals):
            for rank, name in enumerate(signals[signal], 1):
                votes.setdefault(name, []).append(1/rank)
        signals["combined"] = sorted(votes, key=lambda k: (-math.fsum(votes[k]), names[k]))
        confidence = row.get("confidence", {})
        require(isinstance(confidence, dict) and confidence.keys() <= signals.keys()
                and all(probability(p) for p in confidence.values()), "invalid confidence")
        for signal, ranking in signals.items():
            rows.setdefault(signal, []).append((c["truth"], ranking, confidence.get(signal)))
        require(type(row.get("requests")) is int and row["requests"] >= 13,
                "invalid requests")
        total += row["requests"]
    require(not cases, "missing cases")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    result = dict(utc=stamp, split=split, manifest_sha256=pin,
                  reference_sha256=reference_sha256, replay_sha256=digest(data),
                  requests_used=total, requests_per_case=total/case_count,
                  tokenizer_levels=levels,
                  signals={s: metrics(v) for s, v in sorted(rows.items())})
    base = Path(output) / (stamp + "-" + split)
    base.parent.mkdir(parents=True, exist_ok=True)
    base.with_suffix(".json").write_text(json.dumps(result, indent=2), encoding="utf8")
    md = [f"# {split} evaluation {stamp}", "", f"Reference SHA-256: {reference_sha256}",
          "", f"Requests used: {total}", "",
          f"Mean requests per case: {result['requests_per_case']:.4f}", "",
          "| Signal | Top-1 | Top-3 | Abstention | Unknown correctness | ECE |",
          "|---|---:|---:|---:|---:|---:|"]
    for name, m in result["signals"].items():
        cells = ["n/a" if m[k] is None else f"{m[k]:.4f}"
                 for k in ("top1", "top3", "abstention", "unknown_correctness", "ece")]
        md.append("| " + " | ".join([name] + cells) + " |")
    base.with_suffix(".md").write_text("\n".join(md) + "\n", encoding="utf8")
    return result


def paired_study():
    """Replay the pinned experiment from distances without invoking any model."""
    if not __package__:
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from eval.study import train
    from eval.study_report import evaluate

    root = Path(__file__).resolve().parent / "results"
    base = root / "2026-12-23-study"
    data = json.loads((root / (base.name + "-input.json")).read_text(encoding="utf8"))
    training = [
        dict(p=row["feature"]["p"], b=row["feature"]["b"], truth=row["truth"], split="train")
        for row in data["train"]["targets"]
    ]
    models = train(training)
    require(models == data["models"], "training parameters differ from the frozen fit")
    targets = data["blind"]["targets"]
    report = evaluate({"models": models, "targets": [
        {"truth": row["truth"], "feature": row["feature"]} for row in targets
    ]})
    for mode, metrics in report.items():
        require(metrics["predictions"] == [row["prediction"][mode] for row in targets],
                "predictions differ from the locked decisions")

    lines = [
        "# Can we separate two checkpoints with the same tokenizer?",
        "",
        "The combined rule failed the improvement criterion. It abstained on all three "
        "targets. Its training fit gave behavior all the weight. On the unseen family, "
        "all three binary answer profiles were identical.",
        "",
        "| Signal | Top 1 before rejection | Correct accepted / 2 | Coverage / 3 | Unknown rejected | ECE | Brier |",
        "| --- | ---: | ---: | ---: | --- | ---: | ---: |",
    ]
    for mode, m in report.items():
        r = m["reliability5"]
        lines.append(f"| {mode} | {m['top1']:.1%} | {round(m['accuracy']*2)} | "
                     f"{round(m['coverage']*3)} | {m['unknown_rejected']} | "
                     f"{r['ece']:.4f} | {r['brier']:.4f} |")
    lines += [
        "",
        "The tokenizer baseline breaks a uniform tie in favor of the first reference. "
        "Top 3 includes both known models by construction. A rejected known model counts "
        "as incorrect in accepted-correct counts. The three targets include one unknown.",
        "",
        "## Why the probability result is fragile",
        "",
        "The probability rule matched both known models and rejected the unknown. "
        "The threshold was zero. Every comparable known top-five row replayed exactly "
        "(57 of 64 and 64 of 64). Only the second target satisfied the stricter replay "
        "definition requiring all rows, identical supports, log scores within 0.000001 "
        "and 12 matching behavior bits. The unknown received a pre-rejection score "
        "above 0.999 despite having no correct candidate. Do not use these scores as "
        "product confidence. This experiment cannot establish performance on remote "
        "providers, altered weights or unseen serving configurations.",
        "",
        "## Protocol and limits",
        "",
        "Training used Qwen2.5 0.5B and Qwen3 0.6B with Qwen2.5 1.5B as the unknown. "
        "The base encoding matched on study prompts but added tokens differed. "
        "Testing used Pythia 160M and 410M with 70M unknown. All three shared a tokenizer. "
        "Each phase ran two references and three pseudonymous targets in separate "
        "local MLX launches at temperature zero. Scoring saw distances only. "
        "The evaluator controlled the mapping and locked predictions before joining labels.",
        "",
        "Training used 32 prefixes and testing used 64 disjoint prefixes. Each phase "
        "also used 12 questions in four separate categories, alternating category blocks "
        "in file order starting with training. Earlier Qwen pilots saw all 24 questions. "
        "Only nonempty completed answers could score. There were 31 training length stops "
        "and zero in testing. Completed launches used 220 training and 380 test requests. "
        "Two interrupted development attempts are excluded from those totals.",
        "",
        "After a training response exceeded unit mass, we amended collection before fitting "
        "or testing. We withheld whole rows above 1 + 1e-10 and pooled added tokens into "
        "OTHER. Ten training and 28 test rows were empty across five launches per phase. "
        "For each comparison we intersected all three byte supports, kept at least 1% "
        "mass per distribution, pooled remaining mass and averaged Jensen–Shannon "
        "divergence in bits. At least half the original prompts had to survive. "
        "The three test targets retained 55, 55 and 44 prompts. Behavior used binary "
        "answer disagreement. Timing had zero weight.",
        "",
        "We selected weight and scale by known-model Brier error and set rejection "
        "thresholds by balancing correct known acceptance and unknown rejection. "
        "Training had only two known checkpoints and one unknown. ECE and Brier here "
        "measure pre-rejection top correctness across three test targets, counting "
        "the unknown as incorrect. Five and ten bin curves are descriptive. Repeated "
        "prompts do not increase the independent checkpoint count.",
        "",
        "Run `python3 eval/run.py paired-study` to replay the fit and decisions from "
        "[measured distances and revisions](2026-12-23-study-input.json). "
        "See [predictions and calibration bins](2026-12-23-study.json). "
        "This replay does not regenerate model outputs.",
    ]
    base.with_suffix(".json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf8")
    base.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf8")


def replication_study():
    """Reproduce the second fit, block votes and held-out metrics from distances."""
    if not __package__:
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from eval.replication import assess, fit_fixed
    from eval.replication_metrics import metrics

    base = Path(__file__).resolve().parent / "results" / "2026-12-23-replication"
    data = json.loads(base.with_name(base.name + "-input.json").read_text(encoding="utf8"))
    models = fit_fixed([
        dict(p=r["feature"]["p"], b=r["feature"]["b"], truth=r["truth"], split="train")
        for r in data["train"]["targets"]
    ])
    require(models == data["models"], "parameter mismatch")
    for phase in ("train", "blind"):
        for row in data[phase]["targets"]:
            result = assess(models, row["feature"], row["blocks"])
            require(result == row["prediction"], "locked predictions differ")
    targets = data["blind"]["targets"]
    report = {
        mode: metrics([
            {"truth": row["truth"], "prediction": row["prediction"]["predictions"][mode]}
            for row in targets
        ])
        for mode in ("tokenizer", "probability", "behavior", "combined")
    }
    lines = [
        "# Equal-weight replication on SmolLM2",
        "",
        "This exploratory follow-up used a new family and fresh prompts after the "
        "[first experiment](2026-12-23-study.md) failed. Both the equal-weight rule "
        "and probability alone identified two known checkpoints and rejected one "
        "unknown. The tokenizer baseline identified one known checkpoint. "
        "Adding behavior showed no measurable advantage over probability here.",
        "",
        "| Signal | Top 1 before rejection | Correct and accepted / 2 | Accepted / 3 | Unknown rejected | ECE | Brier |",
        "| --- | ---: | ---: | ---: | --- | ---: | ---: |",
    ]
    for mode, m in report.items():
        r = m["reliability5"]
        lines.append(f"| {mode} | {m['top1']:.1%} | {round(m['accuracy']*2)} | "
                     f"{round(m['coverage']*3)} | {m['unknown_rejected']} | "
                     f"{r['ece']:.4f} | {r['brier']:.4f} |")
    lines += [
        "",
        "## What the result means",
        "",
        "The two references were SmolLM2 135M Instruct and 360M base. The 1.7B Instruct "
        "checkpoint was absent from the gallery. One checkpoint counts as one target. "
        "All shared the runtime tokenizer. Uniform ties went to the first reference "
        "for the baseline. Top 3 includes both candidates by construction.",
        "",
        "The two known targets exactly repeated all comparable probability rows "
        "(57 and 56 of 64) and all twelve answer bits. Missing rows prevented a complete "
        "replay. Probability and combined thresholds accepted only zero distance. "
        "The behavior threshold rejected every target. Exact matching can break after "
        "even small changes in serving conditions. Three observations cannot validate "
        "confidence estimates or establish reliable unknown rejection.",
        "",
        "## Reproduction and safeguards",
        "",
        "Training used the same Qwen development checkpoints as the first study and "
        "new questions. No Pythia observations entered training or scoring. We fixed "
        "equal weights on Jensen–Shannon divergence in bits and binary answer mismatch "
        "before collection. The training fit selected scale and rejection cutoff as "
        "in the first study. The winning candidate also needed a strict lead on at "
        "least three quarters of consecutive eight-prefix blocks. The same twelve "
        "behavior scores were used across blocks. This tests sensitivity to prefixes.",
        "",
        "The [prefixes](../replication_prefixes.json) split 32 for development and 64 "
        "for testing. [Questions](../replication_questions.json) alternate groups of "
        "three by category, starting with development. We used separate local MLX launches "
        "for each reference and each pseudonymous target at temperature zero. The "
        "operator held the mapping. Predictions were saved before joining blind labels.",
        "",
        "The runtime pretokenizer differed from the standalone tokenizer file on three "
        "test whitespace prefixes. We kept all three. For all 220 training and 380 test "
        "requests, the server checked prompt bytes and token IDs before generation. "
        "All five launches within each phase matched. We requested one token and five "
        "alternatives per prefix. We capped behavior answers at 64 tokens and counted "
        "length stops as incorrect (43 in training and zero in testing).",
        "",
        "We omitted rows with excess mass above 1 + 1e-10 or no base alternatives. "
        "Nine training and 37 test rows were empty. We pooled unshared symbols into "
        "OTHER and required at least 1% shared mass in each distribution and at "
        "least half the original prompts. Known comparisons retained 51 prompts "
        "each and the unknown retained 47. Both known combined matches won eight "
        "of eight blocks. The unknown won five and also failed the distance cutoff.",
        "",
        "ECE and Brier measure top correctness before rejection, including the "
        "unknown as incorrect. See [five and ten bin curves](2026-12-23-replication.json) "
        "and [revisions, measured distances and locked predictions](2026-12-23-replication-input.json). "
        "Run `python3 eval/run.py replication-study` to reproduce the report from those "
        "distances. This does not rerun inference.",
    ]
    base.with_suffix(".md").write_text(chr(10).join(lines) + chr(10), encoding="utf8")
    base.with_suffix(".json").write_text(json.dumps(report, indent=2, sort_keys=True) + chr(10), encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action", required=True)
    for action, fields in [("freeze", "plan reference manifest"),
                           ("freeze-verified", "plan reference manifest source_manifest controlled_report"),
                           ("replay", "manifest pin reference split predictions output")]:
        cmd = sub.add_parser(action)
        for field in fields.split():
            cmd.add_argument(field)
    sub.add_parser("replication-study")
    sub.add_parser("paired-study")
    args = vars(parser.parse_args())
    action = args.pop("action")
    if action == "replication-study":
        replication_study()
    elif action == "paired-study":
        paired_study()
    elif action == "freeze-verified":
        print(freeze_verified(**args))
    elif action == "freeze":
        print(freeze(**args))
    else:
        replay(**args)
