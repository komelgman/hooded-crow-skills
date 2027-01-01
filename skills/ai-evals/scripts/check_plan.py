"""Check a frozen eval plan against its predecessor or a coverage manifest."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key: {key}")
        result[key] = value
    return result


def label(value):
    return isinstance(value, str) and bool(value.strip()) and value == value.strip()


def mapping(value, where, *, keys=None, optional=()):
    if not isinstance(value, dict) or not all(map(label, value)):
        raise ValueError(f"{where}: expected an object with nonblank keys")
    if keys is not None and set(value) - set(optional) != set(keys):
        raise ValueError(f"{where}: expected fields {', '.join(keys)}")
    return value


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)


def plan_from(path):
    plan = mapping(read(path), path, keys=("protocol", "panels", "checks"), optional=("votes",))
    panels = mapping(plan["panels"], "panels")
    checks = mapping(plan["checks"], "checks")
    if not label(plan["protocol"]) or not panels or not checks:
        raise ValueError("empty protocol, panels or checks")
    for name, units in panels.items():
        if not isinstance(units, list) or not units or not all(map(label, units)) or len(set(units)) != len(units):
            raise ValueError(f"{name}: expected unique, nonblank unit IDs")
    distinct = {}
    for name, spec in checks.items():
        mapping(spec, name, keys=("kind", "evaluator", "panel"),
                optional=("distinct_group", "requirement", "threshold"))
        if "requirement" in spec and not label(spec["requirement"]):
            raise ValueError(f"{name}: invalid requirement")
        if spec["kind"] not in ("code", "human", "model") or not label(spec["evaluator"]):
            raise ValueError(f"{name}: invalid kind or evaluator")
        if not label(spec["panel"]) or spec["panel"] not in panels:
            raise ValueError(f"{name}: unknown panel")
        if "threshold" in spec:
            rule = mapping(spec["threshold"], name, keys=("n", "min_met"))
            if (type(rule["n"]) is not int or type(rule["min_met"]) is not int
                    or not 0 <= rule["min_met"] <= rule["n"]):
                raise ValueError(f"{name}: invalid threshold")
        if "distinct_group" in spec:
            group = spec["distinct_group"]
            if not label(group):
                raise ValueError(f"{name}: invalid distinct_group")
            members = distinct.setdefault(group, {})
            evaluator = spec["evaluator"]
            if evaluator in members:
                raise ValueError(f"{group}: duplicate evaluator in {members[evaluator]} and {name}")
            members[evaluator] = name
    for group, policy in mapping(plan.get("votes", {}), "votes").items():
        mapping(policy, group, keys=("quorum", "veto"))
        members = set(distinct.get(group, {}).values())
        veto = policy["veto"]
        if (type(policy["quorum"]) is not int or not 1 <= policy["quorum"] <= len(members)
                or not isinstance(veto, list) or not all(map(label, veto))
                or len(set(veto)) != len(veto) or not set(veto) <= members
                or len({checks[k]["panel"] for k in members}) != 1):
            raise ValueError(f"{group}: invalid voting policy or different panels")
    unused = set(panels) - {c["panel"] for c in checks.values()}
    if unused:
        raise ValueError(f"panels without checks: {sorted(unused)}")
    return plan


def group_gaps(plan):
    groups = Counter(check["distinct_group"] for check in plan["checks"].values()
                     if "distinct_group" in check)
    return [f"{group}: only one evaluator in distinct_group"
            for group, count in groups.items() if count < 2]


def compare(previous, current, warnings):
    if previous.get("votes", {}) != current.get("votes", {}):
        yield "changed voting policy"
    for name in sorted(current["checks"].keys() - previous["checks"].keys()):
        warnings.append(f"{name}: added check, review scope and voting")
    if previous["protocol"] != current["protocol"]:
        yield f"protocol: {previous['protocol']} -> {current['protocol']}"
    for name, old in previous["checks"].items():
        new = current["checks"].get(name)
        if new is None:
            yield f"{name}: removed check"
            continue
        for field in ("kind", "evaluator", "panel", "distinct_group", "requirement", "threshold"):
            if old.get(field) != new.get(field):
                yield f"{name}: changed {field}: {old.get(field)} -> {new.get(field)}"
        before, after = previous["panels"][old["panel"]], current["panels"][new["panel"]]
        lost = set(before) - set(after)
        added = set(after) - set(before)
        if added:
            warnings.append(f"{name}: added {len(added)} units ({len(before)} -> {len(after)}), "
                            f"first: {min(added)}, review scope and denominator")
        if lost:
            yield f"{name}: removed {len(lost)} units, first: {min(lost)}"


def inspect_report(plan, digest, report, gaps, failed, references):
    coverage = {}
    mapping(report, "report", keys=("plan_sha256", "checks"))
    if report["plan_sha256"] != digest:
        gaps.append("plan_sha256 mismatch")
    actual = mapping(report["checks"], "report.checks")
    for name in sorted(actual.keys() - plan["checks"].keys()):
        gaps.append(f"{name}: unplanned check")
    for name, spec in plan["checks"].items():
        expected = set(plan["panels"][spec["panel"]])
        coverage[name] = {"expected": len(expected), "referenced": 0}
        if name not in actual:
            gaps.append(f"{name}: missing check")
            continue
        row = mapping(actual[name], name)
        allowed = {"evaluator", "decision", "items"}
        if spec["kind"] == "model":
            allowed.add("calibration")
            cal = mapping(row.get("calibration", {}), name + ".calibration")
            if label(cal.get("ref")):
                references.append((name, None, cal["ref"]))
            if set(cal) != {"decision", "ref"} or cal["decision"] != "met" or not label(cal["ref"]):
                gaps.append(f"{name}: missing or unsuccessful calibration")
        if row.keys() - allowed:
            raise ValueError(f"{name}: unexpected fields {sorted(row.keys() - allowed)}")
        if row.get("evaluator") != spec["evaluator"]:
            gaps.append(f"{name}: evaluator mismatch")
        items = mapping(row.get("items", {}), name + ".items")
        coverage[name]["referenced"] = sum(label(items.get(unit)) for unit in expected)
        for unit in sorted(expected - items.keys()):
            gaps.append(f"{name}: missing unit {unit}")
        for unit in sorted(items.keys() - expected):
            gaps.append(f"{name}: unexpected unit {unit}")
        for unit, ref in items.items():
            if not label(ref):
                gaps.append(f"{name}: missing reference for {unit}")
            elif unit in expected:
                references.append((name, unit, ref))
        if row.get("decision") == "missed":
            failed.append(name)
        elif row.get("decision") != "met":
            gaps.append(f"{name}: unresolved decision")
    return coverage


def verify_records(directory, refs, plan, digest, report, coverage, gaps):
    """Check local record identity and recompute binary counts, never execute artifacts."""
    root = directory.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("evidence directory required")
    files = {}
    for row in coverage.values():
        row.update(verified=0, met=0)
    for name, unit, ref in refs:
        filename, _, key = ref.partition("#")
        try:
            if not re.fullmatch(r"[\w-][\w.-]*\.json", filename) or not label(key):
                raise ValueError("expected filename.json#id")
            path = root / filename
            if path.is_symlink() or path.resolve(strict=True).parent != root or not path.is_file():
                raise ValueError("not a local regular file")
            if path not in files:
                data = mapping(read(path), filename, keys=("plan_sha256", "records"))
                if data["plan_sha256"] != digest:
                    raise ValueError("wrong plan digest")
                files[path] = mapping(data["records"], filename)
            record = mapping(files[path].get(key), ref)
            spec = plan["checks"][name]
            if (record.get("check") != name or record.get("evaluator") != spec["evaluator"]
                    or "unit" not in record or record["unit"] != unit):
                raise ValueError("record identity mismatch")
            if unit is None:
                if record.get("verdict") != "met":
                    raise ValueError("calibration not met")
            elif record.get("verdict") in ("met", "missed"):
                coverage[name]["verified"] += 1
                coverage[name]["met"] += int(record["verdict"] == "met")
            else:
                raise ValueError("unresolved verdict")
        except (ValueError, OSError, RuntimeError) as exc:
            gaps.append(f"{name} {unit!r}: {ref}: {exc}")
    for name, row in coverage.items():
        rule = plan["checks"][name].get("threshold")
        if not rule:
            gaps.append(f"{name}: threshold needed for binary recount")
        elif row["verified"] == row["expected"] == rule["n"]:
            row["computed"] = "met" if row["met"] >= rule["min_met"] else "missed"
            if row["computed"] != report["checks"][name].get("decision"):
                gaps.append(f"{name}: decision contradicts records")


def tally(plan, report, failed):
    """Vote on whole check decisions. Missing or uncalibrated rows still block."""
    votes, mandatory = {}, set(failed)
    for group, rule in plan.get("votes", {}).items():
        members = [k for k, c in plan["checks"].items() if c.get("distinct_group") == group]
        decisions = {k: report["checks"].get(k, {}).get("decision") for k in members}
        met = sum(v == "met" for v in decisions.values())
        veto = [k for k in rule["veto"] if decisions[k] == "missed"]
        complete = all(v in ("met", "missed") for v in decisions.values())
        passed = complete and met >= rule["quorum"] and not veto
        votes[group] = {"met": met, "total": len(members), "vetoed_by": veto, "passed": passed}
        if passed:
            mandatory.difference_update(members)
    return votes, mandatory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path, nargs="?")
    parser.add_argument("report", type=Path, nargs="?")
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--strict", action="store_true", help="block warnings and require original rules")
    parser.add_argument("--evidence", type=Path, help="verify local binary verdicts, implies strict")
    parser.add_argument("--describe", action="store_true")
    args = parser.parse_args()
    if args.describe:
        print(json.dumps({
            "schema_version": "1.0", "operation": "check_eval_plan",
            "arguments": [{"name": "plan", "required": True}, {"name": "report", "required": False},
                          {"name": "--previous", "required": False}, {"name": "--strict"},
                          {"name": "--evidence", "required": False}, {"name": "--describe"}],
            "defaults": {"report": None, "previous": None, "strict": False,
                         "evidence": None, "describe": False},
            "side_effects": [], "exit_codes": {"planned_or_reported": 0, "blocked": 1, "invalid": 2}
        }))
        return 0
    if args.plan is None:
        parser.error("plan required")
    try:
        plan = plan_from(args.plan)
        data = json.dumps(plan, sort_keys=True, separators=(",", ":")).encode()
        digest = hashlib.sha256(data).hexdigest()
        if args.evidence and not args.report:
            raise ValueError("--evidence requires report")
        strict = args.strict or bool(args.evidence)
        warnings, refs = [], []
        changes = list(compare(plan_from(args.previous), plan, warnings)) if args.previous else []
        gaps, failed = group_gaps(plan), []
        report = read(args.report) if args.report else {}
        coverage = inspect_report(plan, digest, report, gaps, failed, refs) if args.report else {}
        for ref, count in Counter(r for _, _, r in refs).items():
            if count > 1:
                warnings.append(f"reused reference ({count}): {ref}")
        if args.evidence:
            verify_records(args.evidence, refs, plan, digest, report, coverage, gaps)
        handoff = {}
        for name, spec in plan["checks"].items():
            if "requirement" not in spec:
                warnings.append(f"{name}: missing requirement")
            if "threshold" in spec and spec["threshold"]["n"] != len(plan["panels"][spec["panel"]]):
                gaps.append(f"{name}: threshold denominator differs from panel size")
            actual = report.get("checks", {}).get(name, {})
            handoff[name] = {"requirement": None, **spec,
                             "reported_evaluator": actual.get("evaluator"),
                             "reported_decision": actual.get("decision")}
        status = "reported" if args.report else "planned"
        votes, blocking = tally(plan, report, failed) if args.report else ({}, set())
        if changes or gaps or blocking or (strict and warnings):
            status = "blocked"
        print(json.dumps({"status": status, "plan_sha256": digest, "changes": changes,
                          "mode": "evidence" if args.evidence else "strict" if strict else "archive",
                          "warnings": warnings, "voting_rules": plan.get("votes", {}),
                          "reported_votes": votes, "blocking_misses": sorted(blocking),
                          "gaps": gaps, "missed": failed, "coverage": coverage,
                          "protocol": plan["protocol"], "handoff": handoff}))
        return int(status == "blocked")
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "invalid", "error": str(exc)}))
        return 2


if __name__ == "__main__":
    sys.exit(main())
