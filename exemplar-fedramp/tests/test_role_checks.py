"""Regression tests for role cohesion and CLI entry points."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

if __package__:
    from . import test_scripts
else:
    import test_scripts


class RoleChecksTest(unittest.TestCase):
    """Run the script checks against isolated modules."""

    def check_module(self, check: str, name: str, source: str, failures: int = 0) -> None:
        """Verify discovery and the expected number of failures for one module."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "scripts" / name
            path.parent.mkdir(parents=True)
            path.write_text(source, encoding="utf-8")
            case = test_scripts.ScriptRulesTest(check)
            case.scripts = test_scripts.ScriptReader(root).read_all()
            self.assertEqual(len(case.scripts), 1)
            result = case.run()
            self.assertFalse(result.errors)
            self.assertEqual(len(result.failures), failures, result.failures)

    def test_group_order_is_free(self) -> None:
        self.check_module(
            "test_role_cohesion",
            "demo_cli.py",
            "def main(): pass\nclass A: pass\nclass B: pass\n"
            "class Problem(Exception): pass\n@dataclass\nclass Record: pass\n",
        )

    def test_interleaved_roles_fail_in_nested_module(self) -> None:
        self.check_module(
            "test_role_cohesion",
            "classes/demo.py",
            "class A: pass\n@dataclass\nclass Record: pass\nclass B: pass\n",
            failures=1,
        )

    def test_helpers_need_no_entry_point(self) -> None:
        self.check_module("test_cli_entry_point", "records.py", "class A: pass\n")

    def test_cli_requires_one_top_level_main(self) -> None:
        for count in range(3):
            with self.subTest(count=count):
                self.check_module(
                    "test_cli_entry_point",
                    "demo_cli.py",
                    "class Demo:\n    def main(self): pass\n" + "def main(): pass\n" * count,
                    failures=0 if count == 1 else 1,
                )
