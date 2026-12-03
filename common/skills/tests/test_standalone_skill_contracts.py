import json
import unittest
from pathlib import Path

from common.skills.validate_contract import validate_describe

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
SOURCE_SUFFIXES = {".py", ".sh"}


class StandaloneSkillContractTest(unittest.TestCase):
    def test_describe_contract_has_no_runtime_schema_location(self):
        value = {
            "schema_version": "1.0",
            "operation": "example",
            "arguments": [],
            "defaults": {},
            "side_effects": [],
            "exit_codes": {"success": 0},
        }
        schema = json.loads((REPOSITORY_ROOT / "common/skills/describe.schema.json").read_text(encoding="utf-8"))

        self.assertEqual(validate_describe(value), [])
        self.assertNotIn("output_schema", schema["required"])
        self.assertNotIn("output_schema", schema["properties"])

    def test_skill_scripts_do_not_expose_development_schema_metadata(self):
        references = []
        script_directories = list((REPOSITORY_ROOT / "skills").glob("*/scripts"))
        self.assertTrue(script_directories)
        for script_directory in script_directories:
            for path in script_directory.rglob("*"):
                if not path.is_file() or path.suffix not in SOURCE_SUFFIXES:
                    continue
                if "output_schema" in path.read_text(encoding="utf-8"):
                    references.append(path.relative_to(REPOSITORY_ROOT).as_posix())

        self.assertEqual(references, [])

    def test_skill_scripts_do_not_reference_common_directory(self):
        references = []
        script_directories = [
            *(REPOSITORY_ROOT / "skills").glob("*/scripts"),
        ]
        self.assertTrue(script_directories)
        for script_directory in script_directories:
            for path in script_directory.rglob("*"):
                if not path.is_file() or path.suffix not in SOURCE_SUFFIXES:
                    continue

                if "common/" in path.read_text(encoding="utf-8"):
                    references.append(path.relative_to(REPOSITORY_ROOT).as_posix())

        self.assertEqual(references, [])


if __name__ == "__main__":
    unittest.main()
