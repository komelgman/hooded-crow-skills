"""Check that two judges saw the same saved answers and flag cases for review."""
import json
from pathlib import Path

from .behavior import compare, dataset


def _rows(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()]


def compare_judges(left, right, answers, before, after):
    """Return disagreements and regressions for one actor and two versions."""
    panels = []
    labels = (before, after)
    for path in (left, right):
        compare(path, before, after)  # Reject stale controls and incomplete sets.
        rows = _rows(path)
        panels.append((rows[0], {(r["label"], r["case"]): r for r in rows if "label" in r}))
    a, b = (meta for meta, _ in panels)
    if a["judge"] == b["judge"] or (a["seed"], a["runner_sha256"]) != (b["seed"], b["runner_sha256"]):
        raise ValueError("Expected two judges with the same seed and runner")

    configs = set()
    cases = dataset()
    disagreements, regressions, uncertain = [], {}, []
    for label in labels:
        original = _rows(answers[label])
        if len(original) != len(cases) or {r["id"] for r in original} != cases.keys():
            raise ValueError(f"Incomplete answer set in {label}")
        for row in original:
            key = label, row["id"]
            configs.add((row["actor"], row["think"], row["seed"]))
            verdicts = []
            for meta, ratings in panels:
                if (meta["cases_sha256"] != row["cases_sha256"] or meta["judge"] == row["actor"]
                        or ratings[key]["answer"] != row["answer"]):
                    raise ValueError(f"Invalid comparison for {key}")
                verdicts.append(ratings[key]["grade"]["verdict"])
            if verdicts[0] != verdicts[1]:
                disagreements.append(key)
            if "uncertain" in verdicts:
                uncertain.append(key)
    if len(configs) != 1:
        raise ValueError("Actor, thinking mode or seed changed between answers")
    for meta, ratings in panels:
        regressions[meta["judge"]] = [
            case for case in cases
            if ratings[before, case]["grade"]["verdict"] == "pass"
            and ratings[after, case]["grade"]["verdict"] == "fail"
        ]
    return dict(disagreements=disagreements, uncertain=uncertain, regressions=regressions)
