"""Check the skill folder against the Agent Skills specification and SPEC.md 5.2, 5.3, and 5.8.

Run from the skill folder with: .venv/bin/python -m unittest
"""

import re
import unittest
from dataclasses import dataclass
from pathlib import Path

# The skill folder is the parent of this tests/ folder.
SKILL_ROOT = Path(__file__).resolve().parent.parent

# SPEC.md 5.3 lists the folders a skill folder may contain.
ALLOWED_FOLDERS = frozenset(
    {"scripts", "rules", "data", "templates", "outputs", "schema", "tests", "evals", "generated"}
)

# The local virtual environment is not part of the skill, so the folder tests skip it.
LOCAL_FOLDERS = frozenset({".venv"})


@dataclass(frozen=True)
class SkillRecord:
    """The parts of a skill folder that the tests check.

    A field the frontmatter leaves out holds an empty string, and its
    has_ flag is False.

    >>> SkillRecord(
    ...     folder_name="demo",
    ...     has_frontmatter=True,
    ...     name="demo",
    ...     description="A demo.",
    ...     has_compatibility=False,
    ...     compatibility="",
    ...     line_count=4,
    ...     last_section="## 8. Sources",
    ...     folder_names=("scripts",),
    ... ).name
    'demo'
    """

    folder_name: str
    has_frontmatter: bool
    name: str
    description: str
    has_compatibility: bool
    compatibility: str
    line_count: int
    last_section: str
    folder_names: tuple[str, ...]


class SkillReadError(Exception):
    """Raised when the skill folder or its SKILL.md cannot be read."""


class SkillReader:
    """Read a skill folder into a SkillRecord."""

    def __init__(self, root: Path) -> None:
        """Store the skill folder to read.

        Args:
            root: The skill folder, which holds SKILL.md.
        """
        self._root = root

    def read(self) -> SkillRecord:
        """Return the frontmatter fields, line count, and folders of the skill.

        Returns:
            A SkillRecord for the skill folder.

        Raises:
            SkillReadError: If SKILL.md or the folder listing cannot be read.
                The original OSError is chained as the cause.
        """
        try:
            text = (self._root / "SKILL.md").read_text(encoding="utf-8")
            folder_names = tuple(
                sorted(
                    path.name
                    for path in self._root.iterdir()
                    if path.is_dir() and path.name not in LOCAL_FOLDERS
                )
            )
        except OSError as error:
            raise SkillReadError(f"Cannot read the skill folder: {error}") from error
        lines = text.splitlines()
        has_frontmatter = self._has_frontmatter(lines)
        fields = self._parse_frontmatter(lines) if has_frontmatter else {}
        return SkillRecord(
            folder_name=self._root.name,
            has_frontmatter=has_frontmatter,
            name=fields.get("name", ""),
            description=fields.get("description", ""),
            has_compatibility="compatibility" in fields,
            compatibility=fields.get("compatibility", ""),
            # wc -l counts newline characters, so count them the same way.
            line_count=text.count("\n"),
            # The last level-2 heading opens the last section.
            last_section=([line for line in lines if line.startswith("## ")] or [""])[-1],
            folder_names=folder_names,
        )

    # Private: it serves read() alone and assumes lines came from SKILL.md.
    @staticmethod
    def _has_frontmatter(lines: list[str]) -> bool:
        """Return whether the lines open with a frontmatter block between two "---" lines.

        Args:
            lines: The lines of SKILL.md.

        Returns:
            True when the first line is "---" and a later line closes the block.

        >>> SkillReader._has_frontmatter(["---", "name: demo", "---", "# Demo"])
        True
        >>> SkillReader._has_frontmatter(["# Demo"])
        False
        """
        return (
            bool(lines)
            and lines[0].strip() == "---"
            and "---" in (line.strip() for line in lines[1:])
        )

    # Private: it serves read() alone and assumes _has_frontmatter returned True.
    @staticmethod
    def _parse_frontmatter(lines: list[str]) -> dict[str, str]:
        """Return the top-level "key: value" pairs of the frontmatter block.

        Indented lines belong to a nested map, such as metadata, and are
        skipped. Surrounding quotes are removed from each value.

        Args:
            lines: The lines of SKILL.md, opening with a frontmatter block.

        Returns:
            Each top-level key mapped to its value as a string.

        >>> SkillReader._parse_frontmatter(["---", "name: demo", '  author: "x"', "---"])
        {'name': 'demo'}
        """
        end = [line.strip() for line in lines[1:]].index("---") + 1
        fields = {}
        for line in lines[1:end]:
            match = re.match(r"^([A-Za-z][\w-]*):\s*(.*)$", line)
            if match:
                fields[match[1]] = match[2].strip().strip("\"'")
        return fields


class SkillFolderTest(unittest.TestCase):
    """Check one rule per test, citing the rule's source in the docstring."""

    @classmethod
    def setUpClass(cls) -> None:
        """Read the skill folder once for every test.

        Raises:
            SkillReadError: If the skill folder cannot be read.
        """
        cls.skill = SkillReader(SKILL_ROOT).read()

    def test_skill_md_has_frontmatter(self) -> None:
        """Agent Skills specification, SKILL.md format: "The `SKILL.md` file must contain YAML frontmatter followed by Markdown content."

        Raises:
            AssertionError: If SKILL.md does not open with a frontmatter block.
        """
        self.assertTrue(self.skill.has_frontmatter)

    def test_name_length(self) -> None:
        """Agent Skills specification, name field: "Must be 1-64 characters".

        Raises:
            AssertionError: If name is empty or longer than 64 characters.
        """
        self.assertTrue(1 <= len(self.skill.name) <= 64, self.skill.name)

    def test_name_characters(self) -> None:
        """Agent Skills specification, name field: "May only contain unicode lowercase alphanumeric characters (`a-z`, `0-9`) and hyphens (`-`)".

        Raises:
            AssertionError: If name holds any other character.
        """
        self.assertRegex(self.skill.name, r"^[a-z0-9-]+$")

    def test_name_hyphen_ends(self) -> None:
        """Agent Skills specification, name field: "Must not start or end with a hyphen (`-`)".

        Raises:
            AssertionError: If name starts or ends with a hyphen.
        """
        self.assertFalse(
            self.skill.name.startswith("-") or self.skill.name.endswith("-")
        )

    def test_name_consecutive_hyphens(self) -> None:
        """Agent Skills specification, name field: "Must not contain consecutive hyphens (`--`)".

        Raises:
            AssertionError: If name contains "--".
        """
        self.assertNotIn("--", self.skill.name)

    def test_name_matches_folder(self) -> None:
        """Agent Skills specification, name field: "Must match the parent directory name".

        Raises:
            AssertionError: If name differs from the skill folder's name.
        """
        self.assertEqual(self.skill.name, self.skill.folder_name)

    def test_description_length(self) -> None:
        """Agent Skills specification, description field: "Must be 1-1024 characters".

        Raises:
            AssertionError: If description is empty or longer than 1024 characters.
        """
        self.assertTrue(1 <= len(self.skill.description) <= 1024)

    def test_compatibility_length(self) -> None:
        """Agent Skills specification, compatibility field: "Must be 1-500 characters if provided".

        Raises:
            AssertionError: If compatibility is present and empty or longer than 500 characters.
            unittest.SkipTest: If the frontmatter has no compatibility field.
        """
        if not self.skill.has_compatibility:
            self.skipTest("SKILL.md has no compatibility field.")
        self.assertTrue(1 <= len(self.skill.compatibility) <= 500)

    def test_skill_md_line_count(self) -> None:
        """Agent Skills specification, progressive disclosure: "Keep your main `SKILL.md` under 500 lines."

        Raises:
            AssertionError: If SKILL.md has 500 lines or more, as counted by wc -l.
        """
        self.assertLess(self.skill.line_count, 500)

    def test_no_references_folder(self) -> None:
        """SPEC.md 5.2: a skill folder MUST NOT name a folder references.

        Raises:
            AssertionError: If the skill folder contains a folder named references.
        """
        self.assertNotIn("references", self.skill.folder_names)

    def test_folders_on_allowed_list(self) -> None:
        """SPEC.md 5.3: folders in the skill folder are limited to the allowed list.

        Raises:
            AssertionError: If the skill folder contains a folder not on the list.
        """
        self.assertLessEqual(set(self.skill.folder_names), ALLOWED_FOLDERS)

    def test_sources_last(self) -> None:
        """SPEC.md 5.8: sources are the last section of SKILL.md.

        Raises:
            AssertionError: If the last section of SKILL.md is not Sources.
        """
        self.assertTrue(self.skill.last_section.endswith("Sources"))


if __name__ == "__main__":
    unittest.main()
