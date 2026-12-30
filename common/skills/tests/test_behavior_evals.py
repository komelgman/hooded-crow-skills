"""Offline checks for the eval protocol. Only a model run measures skill behaviour."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common.skills.evals import behavior
from common.skills.evals.comparison import compare_judges


class BehaviorProtocolTests(unittest.TestCase):
    def test_retries_once_without_counting_technical_errors_as_failures(self):
        case = {"criterion": "synthetic criterion"}
        with patch.object(behavior, "chat", side_effect=[
                behavior.IncompleteResponse(), '{"reason":"matched","verdict":"pass"}']) as chat:
            grade = behavior.assess("judge", case, "reply", 42)
            self.assertEqual([call.args[3] for call in chat.call_args_list], [42, 43])
            self.assertEqual((grade["verdict"], grade["attempts"]), ("pass", 2))
        with patch.object(behavior, "chat", side_effect=['{"verdict":', '{"verdict":"fail"}']):
            grade = behavior.assess("judge", case, "reply", 42)
            self.assertTrue(grade["error"])
            self.assertEqual(grade["verdict"], "uncertain")

    def test_blind_scoring_and_saved_answers(self):
        cases = json.loads((behavior.HERE / "cases.json").read_bytes())
        self.assertEqual(len(cases), len(behavior.dataset()))
        controls = json.loads((behavior.HERE / "controls.json").read_bytes())
        self.assertEqual({row["expected"] for row in controls}, {"pass", "fail"})

        def reply(model, system, data, seed, *, judge=False, think=False):
            if judge:
                self.assertEqual(set(data), {"criterion", "answer"})
                self.assertEqual(model, "judge")
                return '{"reason":"test only","verdict":"uncertain"}'
            self.assertEqual(set(data), {"context", "task"})
            self.assertEqual(model, "actor")
            return "synthetic answer"

        with tempfile.TemporaryDirectory() as folder, patch.object(behavior, "chat", side_effect=reply):
            root = Path(folder)
            for name in behavior.ROLES["both"]:
                (root / name).mkdir()
                (root / name / "SKILL.md").write_text(name, encoding="utf-8")
            answers, grades = root / "answers", root / "grades"
            behavior.generate(root, answers, "actor")
            with self.assertRaisesRegex(ValueError, "Same model"):
                behavior.evaluate({"v1": answers}, grades, "actor")
            behavior.evaluate({"v1": answers, "v2": answers}, grades, "judge")
            rows = [json.loads(line) for line in grades.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(rows), len(controls) + 2 * len(cases))
            self.assertTrue(all(r["grade"]["verdict"] == "uncertain" for r in rows))
            calibration, changes = behavior.compare(grades, "v1", "v2")
            self.assertEqual(sum(map(len, calibration.values())), len(controls))
            self.assertEqual(changes, {("uncertain", "uncertain"): list(behavior.dataset())})
            second = root / "second"
            inputs = {"v1": answers, "v2": answers}
            for row in rows:
                row["judge"] = "second"
            rows[len(controls)]["grade"]["verdict"] = "pass"
            rows[len(controls) + len(cases)]["grade"]["verdict"] = "fail"

            def save_second():
                second.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

            save_second()
            review = compare_judges(grades, second, inputs, "v1", "v2")
            self.assertEqual(review["regressions"]["second"], [cases[0]["id"]])
            self.assertEqual(review["disagreements"], [("v1", cases[0]["id"]), ("v2", cases[0]["id"])])
            rows[-1]["answer"] = "different reply"
            save_second()
            with self.assertRaisesRegex(ValueError, "Invalid comparison"):
                compare_judges(grades, second, inputs, "v1", "v2")
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                behavior.compare(grades, "v1", "absent")
            with self.assertRaises(FileExistsError):
                behavior.generate(root, answers, "actor")
            answers.write_text("", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Missing"):
                behavior.evaluate({"v2": answers}, root / "other", "judge")
