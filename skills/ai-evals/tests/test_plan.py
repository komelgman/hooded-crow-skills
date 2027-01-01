"""Exercise the public command from a copied skill, without models or network."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest


class CoverageTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.skill = self.root / "ai-evals"
        shutil.copytree(Path(__file__).resolve().parents[1], self.skill,
                        ignore=shutil.ignore_patterns("tests", "__pycache__"))
        self.prior = self.skill / "assets/plan.json"
        self.plan = json.loads(self.prior.read_text(encoding="utf-8"))
        self.report = json.loads((self.skill / "assets/report.json").read_text(encoding="utf-8"))
        self.report["checks"]["meaning_b"]["items"]["new/q2"] = "meaning_b.jsonl#new/q2"

    def invoke(self, *args, code=0):
        result = subprocess.run(
            [sys.executable, "-B", self.skill / "scripts/check_plan.py", *args],
            capture_output=True, cwd=self.root, timeout=10, encoding="utf-8")
        self.assertEqual(result.returncode, code, (result.stdout, result.stderr))
        return json.loads(result.stdout)

    def save(self, filename, data):
        path = self.root / filename
        path.write_text(json.dumps(data, sort_keys=True), encoding="utf-8")
        return path

    def audit(self, code=1):
        return self.invoke(self.prior, self.save("out.json", self.report), code=code)

    def test_example_catches_a_missing_verdict_despite_claimed_success(self):
        out = self.invoke(self.prior, self.skill / "assets/report.json", code=1)
        self.assertEqual(out["status"], "blocked")
        self.assertEqual(out["gaps"], ["meaning_b: missing unit new/q2"])

    def test_installed_links_and_completed_pair(self):
        for doc in self.skill.rglob("*.md"):
            for link in re.findall(r"\]\(([^)]+)\)", doc.read_text(encoding="utf-8")):
                path = link.partition("#")[0]
                if not path:
                    continue
                target = (doc.parent / path).resolve()
                self.assertTrue(target.is_relative_to(self.skill) and target.is_file(), link)
        out = self.invoke(self.save("план.json", self.plan), "--previous", self.prior)
        self.assertEqual(out["status"], "planned")
        self.assertEqual(out["plan_sha256"], self.report["plan_sha256"])
        self.assertEqual(self.audit(0)["status"], "reported")

    def test_previous_judge_cannot_disappear_in_new_plan(self):
        del self.plan["checks"]["meaning_b"]
        out = self.invoke(self.save("new.json", self.plan), "--previous", self.prior, code=1)
        self.assertIn("meaning_b: removed check", out["changes"])
        self.assertIn("meaning: only one evaluator in distinct_group", out["gaps"])

    def test_distinct_groups_do_not_accept_blank_names(self):
        self.plan["checks"]["meaning_a"]["distinct_group"] = " "
        out = self.invoke(self.save("new.json", self.plan), code=2)
        self.assertIn("invalid distinct_group", out["error"])

    def test_protocol_change_alone_requires_review(self):
        self.plan["protocol"] = "lower-threshold"
        out = self.invoke(self.save("new.json", self.plan), "--previous", self.prior, code=1)
        self.assertEqual(out["changes"], ["protocol: archive-pair-v2 -> lower-threshold"])

    def test_handoff_keeps_completed_requirements_and_judges(self):
        out = self.audit(0)
        self.assertEqual(out["protocol"], self.plan["protocol"])
        self.assertEqual(out["handoff"].keys(), self.plan["checks"].keys())
        for name, check in self.plan["checks"].items():
            self.assertEqual(out["handoff"][name], {
                **check, "reported_evaluator": check["evaluator"], "reported_decision": "met"})
        self.report["checks"]["meaning_a"]["evaluator"] = "substitute"
        del self.report["checks"]["meaning_b"]
        rows = self.audit()["handoff"]
        self.assertEqual(rows["meaning_a"]["evaluator"], "judge-a@rubric1")
        self.assertEqual(rows["meaning_a"]["reported_evaluator"], "substitute")
        self.assertIsNone(rows["meaning_b"]["reported_decision"])
        self.assertIn("≥9/10", rows["meaning_b"]["requirement"])

    def test_changed_and_lost_thresholds_require_review(self):
        row = self.plan["checks"]["meaning_a"]
        row["requirement"] = row["requirement"].replace("≥9", ">9")
        for _ in range(2):
            out = self.invoke(self.save("new.json", self.plan), "--previous", self.prior, code=1)
            self.assertNotEqual(out["plan_sha256"], self.report["plan_sha256"])
            self.assertIn("meaning_a: changed requirement", out["changes"][0])
            row.pop("requirement", None)

    def test_legacy_rule_is_unknown_and_blank_rule_is_invalid(self):
        row = self.plan["checks"]["sources"]
        del row["requirement"]
        out = self.invoke(self.save("old.json", self.plan))
        self.assertIsNone(out["handoff"]["sources"]["requirement"])
        row["requirement"] = " "
        self.assertIn("invalid requirement", self.invoke(self.save("bad.json", self.plan), code=2)["error"])

    def test_different_evaluators_only_when_requested(self):
        a, b = (self.plan["checks"][k] for k in ("meaning_a", "meaning_b"))
        for check in (a, b):
            check.pop("distinct_group", None)
        b["evaluator"] = a["evaluator"]
        self.assertEqual(self.invoke(self.save("new.json", self.plan))["status"], "planned")
        a["distinct_group"] = b["distinct_group"] = "meaning"
        out = self.invoke(self.save("new.json", self.plan), code=2)
        self.assertIn("duplicate evaluator", out["error"])

    def test_distinct_requirement_cannot_silently_disappear(self):
        for name in ("meaning_a", "meaning_b"):
            del self.plan["checks"][name]["distinct_group"]
        out = self.invoke(self.save("new.json", self.plan), "--previous", self.prior, code=1)
        self.assertEqual(len(out["changes"]), 2)

    def test_larger_panel_preserves_previously_required_units(self):
        self.plan["panels"]["paired"].extend(["base/q3", "new/q3"])
        out = self.invoke(self.save("new.json", self.plan), "--previous", self.prior)
        self.assertEqual(out["changes"], [])
        self.assertIn("4 -> 6", out["warnings"][0])
        self.invoke(self.save("larger.json", self.plan), "--previous", self.prior, "--strict", code=1)

    def test_strict_legacy_and_reuse(self):
        del self.plan["checks"]["sources"]["requirement"]
        old = self.save("archive.json", self.plan)
        self.assertTrue(self.invoke(old)["warnings"])
        self.assertEqual(self.invoke(old, "--strict", code=1)["mode"], "strict")
        self.report["checks"]["meaning_a"]["calibration"]["ref"] = "meaning_b.jsonl#new/q2"
        self.assertIn("reused reference", self.audit(0)["warnings"][0])
        self.invoke(self.prior, self.save("reused.json", self.report), "--strict", code=1)

    def records(self):
        checks = self.plan["checks"]
        for spec in checks.values():
            spec["threshold"] = {"n": 4, "min_met": 3}
            spec["requirement"] = "At least three of four."
        plan = self.save("binary.json", self.plan)
        digest = self.invoke(plan, "--strict")["plan_sha256"]
        self.report["plan_sha256"] = digest
        self.book = {"plan_sha256": digest, "records": {}}
        for name, row in self.report["checks"].items():
            for unit in [*row["items"], *([None] if "calibration" in row else [])]:
                key = name + "/" + (unit or "control")
                self.book["records"][key] = {"check": name, "unit": unit,
                                             "evaluator": row["evaluator"], "verdict": "met"}
                if unit is None:
                    row["calibration"]["ref"] = "book.json#" + key
                else:
                    row["items"][unit] = "book.json#" + key
        return plan

    def verify(self, plan, code=1):
        self.save("book.json", self.book)
        return self.invoke(plan, self.save("report.json", self.report), "--evidence", self.root, code=code)

    def test_binary_recount_and_exact_boundary(self):
        plan = self.records()
        records = self.book["records"]
        records["sources/base/q1"]["verdict"] = "missed"
        row = self.verify(plan, 0)["coverage"]["sources"]
        self.assertEqual((row["verified"], row["met"], row["computed"]), (4, 3, "met"))
        records["sources/base/q2"]["verdict"] = "missed"
        self.assertIn("sources: decision contradicts records", self.verify(plan)["gaps"])
        self.report["checks"]["sources"]["decision"] = "missed"
        self.assertEqual(self.verify(plan)["blocking_misses"], ["sources"])

    def test_evidence_identity_calibration_and_paths(self):
        plan = self.records()
        data = self.book["records"]
        data["meaning_a/control"]["verdict"] = "missed"
        data["meaning_a/base/q1"]["evaluator"] = "other"
        data["meaning_b/base/q2"]["unit"] = "other"
        del data["sources/base/q1"]
        self.report["checks"]["sources"]["items"]["new/q2"] = "../book.json#anything"
        out = self.verify(plan)
        self.assertEqual(len(out["gaps"]), 5)
        self.assertEqual(out["coverage"]["sources"]["verified"], 2)
        self.book["plan_sha256"] = "other"
        self.assertTrue(any("wrong plan digest" in g for g in self.verify(plan)["gaps"]))

    def test_evidence_needs_report_threshold_and_files(self):
        self.invoke(self.prior, "--evidence", self.root, code=2)
        out = self.invoke(self.prior, self.save("r.json", self.report), "--evidence", self.root, code=1)
        self.assertIn("sources: threshold needed for binary recount", out["gaps"])
        self.assertEqual(out["coverage"]["sources"]["verified"], 0)

    def test_binary_example_is_a_false_acceptance(self):
        folder = self.skill / "assets/binary"
        args = (folder / "plan.json", folder / "report.json")
        self.assertEqual(self.invoke(*args, "--strict")["status"], "reported")
        out = self.invoke(*args, "--evidence", folder, code=1)
        self.assertEqual(out["gaps"], ["export: decision contradicts records"])
        self.assertEqual(out["coverage"]["export"]["computed"], "missed")

    def test_denominator_and_invalid_counts(self):
        rule = {"n": 3, "min_met": 2}
        self.plan["checks"]["sources"]["threshold"] = rule
        out = self.invoke(self.save("p.json", self.plan), code=1)
        self.assertIn("denominator", out["gaps"][0])
        for count in (True, 4, -1, 1.5):
            rule["min_met"] = count
            self.invoke(self.save("p.json", self.plan), code=2)

    def test_quorum_and_veto_never_excuse_missing_judges(self):
        self.plan["votes"] = {"meaning": {"quorum": 1, "veto": ["meaning_b"]}}
        plan = self.records()
        for name in ("meaning_a", "meaning_b"):
            self.report["checks"][name]["decision"] = "missed"
            for i in (1, 2):
                self.book["records"][f"{name}/new/q{i}"]["verdict"] = "missed"
            out = self.verify(plan, 0 if name == "meaning_a" else 1)
            self.assertEqual(out["missed"], [name])
            self.assertEqual(out["reported_votes"]["meaning"]["passed"], name == "meaning_a")
            self.report["checks"][name]["decision"] = "met"
            for i in (1, 2):
                self.book["records"][f"{name}/new/q{i}"]["verdict"] = "met"
        del self.report["checks"]["meaning_a"]
        self.assertIn("meaning_a: missing check", self.verify(plan)["gaps"])

    def test_votes_are_frozen(self):
        self.plan["votes"] = {"meaning": {"quorum": 2, "veto": []}}
        out = self.invoke(self.save("p.json", self.plan), "--previous", self.prior, code=1)
        self.assertIn("changed voting policy", out["changes"])
        self.plan["votes"]["meaning"]["veto"] = ["sources"]
        self.invoke(self.save("p.json", self.plan), code=2)

    def test_preflight_detects_substitution_and_reduced_coverage(self):
        self.plan["checks"]["meaning_a"]["evaluator"] = "other"
        self.plan["panels"]["paired"].pop()
        out = self.invoke(self.save("new.json", self.plan), "--previous", self.prior, code=1)
        self.assertTrue(any("meaning_a: changed" in msg for msg in out["changes"]))
        self.assertTrue(any("meaning_a: removed" in msg for msg in out["changes"]))
        self.assertTrue(any("sources: removed" in msg for msg in out["changes"]))

    def test_report_cannot_drop_judge_or_hide_missing_trial(self):
        del self.report["checks"]["meaning_a"]
        items = self.report["checks"]["meaning_b"]["items"]
        items["new/q3"] = items.pop("new/q2")
        out = self.audit()
        gaps = out["gaps"]
        self.assertEqual(out["coverage"]["meaning_a"], {"expected": 4, "referenced": 0})
        self.assertEqual(out["coverage"]["meaning_b"], {"expected": 4, "referenced": 3})
        self.assertIn("meaning_a: missing check", gaps)
        self.assertIn("meaning_b: missing unit new/q2", gaps)
        self.assertIn("meaning_b: unexpected unit new/q3", gaps)

    def test_failure_remains_visible_alongside_untrusted_scores(self):
        checks = self.report["checks"]
        checks["meaning_a"]["decision"] = "missed"
        checks["meaning_b"]["calibration"]["decision"] = "missed"
        checks["sources"]["decision"] = "unknown"
        out = self.audit()
        self.assertEqual(out["missed"], ["meaning_a"])
        self.assertEqual(len(out["gaps"]), 2)

    def test_mismatched_plan_judge_and_missing_references(self):
        self.report["plan_sha256"] = "other"
        row = self.report["checks"]["meaning_b"]
        row["evaluator"] = "judge-a@rubric1"
        del row["calibration"]
        row["items"]["new/q2"] = " "
        out = self.audit()
        self.assertEqual(len(out["gaps"]), 4)
        self.assertEqual(out["coverage"]["meaning_b"]["referenced"], 3)

    def test_invalid_inputs_do_not_report_success(self):
        path = self.root / "duplicate.json"
        path.write_text('{"checks": {}, "checks": {}}', encoding="utf-8")
        self.assertIn("duplicate", self.invoke(path, code=2)["error"])
        for units in ([], ["a", "a"], [None], [" "]):
            self.plan["panels"]["paired"] = units
            self.assertEqual(self.invoke(self.save("plan.json", self.plan), code=2)["status"], "invalid")

    def test_objective_check_alone_when_scope_is_explicit(self):
        self.plan["checks"] = {"sources": self.plan["checks"]["sources"]}
        self.plan["protocol"] = "retrieval-only"
        path = self.save("new.json", self.plan)
        digest = self.invoke(path)["plan_sha256"]
        self.assertNotEqual(digest, self.report["plan_sha256"])
        self.report["plan_sha256"] = digest
        self.report["checks"] = {"sources": self.report["checks"]["sources"]}
        self.assertEqual(self.invoke(path, self.save("out.json", self.report))["status"], "reported")
