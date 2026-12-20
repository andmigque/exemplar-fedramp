"""Exercise the CLI with local release archives and a disposable installation."""

import io
import json
import shutil
import sys
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


class FedrampTest(unittest.TestCase):
    """Run the command against real files without contacting GitHub."""

    def setUp(self) -> None:
        """Load a fresh copy so no test can replace installed user data."""
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        scripts = self.root / "scripts"
        shutil.copytree(Path(__file__).resolve().parents[1] / "scripts", scripts)
        with patch.dict(sys.modules), patch.object(sys, "path", [str(scripts), *sys.path]):
            for module in ("fedramp_cli", "classes", "exceptions", "records"):
                sys.modules.pop(module, "")
            import classes
            import fedramp_cli

        self.data = classes
        self.cli = fedramp_cli
        self.assertEqual(self.data.SKILL_ROOT, self.root.resolve())
        self.download = patch.object(classes.Downloader, "_open", side_effect=self.response)
        self.requests = self.download.start()
        self.addCleanup(self.download.stop)

    @staticmethod
    def archive(files: dict) -> io.BytesIO:
        """Build an in-memory ZIP with a commit and formatted JSON."""
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as archive:
            archive.comment = b"sample-commit"
            for name, contents in files.items():
                archive.writestr(name, json.dumps(contents, indent=2))
        output.seek(0)
        return output

    def response(self, url: str) -> io.BytesIO:
        """Supply two releases with different matches and one Marketplace product."""
        data = self.data
        if url == data.RULES_LATEST_URL:
            return io.BytesIO(b'{"info":{"version":"1","meta":{"baseline":"TEST"}}}')
        if url == data.MARKETPLACE_URL:
            product = {"serviceIdentification": {"fedRampPackageId": "X", "serviceName": "AI"}}
            return self.archive({
                data.PRODUCTS_FILE: {"data": {"frc-cso-pkg": [product]}},
                data.CHANGELOG_FILE: {"data": {"certprocessstatuschangelog": []}},
            })
        for version, word in (("1", "Alpha"), ("2", "Beta")):
            if url == data.RULES_RELEASE_URL.format(name="TEST.v" + version):
                return self.archive({
                    data.RULES_FILE: {
                        "info": {"version": version, "meta": {"baseline": "TEST"}},
                        "FRD": {"data": {"all": {"FRD-ABC": {"definition": word + " AI"}}}},
                    },
                    data.SCHEMA_FILE: {"type": "object", "required": ["info", "FRD"]},
                    "unused.min.json": {},
                })
        raise AssertionError(f"Unexpected request for {url}")

    def command(self, *args: str, status: int = 0) -> dict:
        """Check the exit code and streams before returning the JSON result."""
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(sys, "argv", ["fedramp_cli.py", *args]):
            with redirect_stdout(stdout), redirect_stderr(stderr):
                result = self.cli.main()
        self.assertEqual(result, status, stderr.getvalue())
        value = json.loads(stdout.getvalue())
        self.assertEqual(stderr.getvalue().strip(), value.get("error", ""))
        return value

    def test_first_search_and_named_release(self) -> None:
        """Search should install once and respect an explicitly updated release."""
        first = self.command("search", "AI")
        self.assertEqual(first["release"]["name"], "TEST.v1")
        self.assertEqual(first["rules"]["count"], 1)
        self.assertEqual(first["marketplace"]["count"], 1)
        self.assertEqual(first["snapshot"]["commit"], "sample-commit")
        self.assertEqual(first["rules"]["matches"][0]["stable_id"], "FRD-ABC")
        self.assertEqual({p.name for p in self.root.iterdir()}, {"scripts", "data", "generated"})
        self.assertFalse((self.data.RULES_DIR / "unused.min.json").exists())
        self.requests.reset_mock()
        self.assertEqual(self.command("search", "Beta")["rules"]["count"], 0)
        self.assertEqual(self.command("show", "rules")["info"]["version"], "1")
        self.requests.assert_not_called()
        self.command("update", "--release", "TEST.v2")
        current = self.command("search", "Beta")
        self.assertEqual(current["release"]["name"], "TEST.v2")
        self.assertEqual(current["rules"]["count"], 1)

    def test_show_never_installs(self) -> None:
        """An empty installation must stay empty on show."""
        self.command("show", "marketplace", status=5)
        self.requests.assert_not_called()
        self.assertEqual([p.name for p in self.root.iterdir()], ["scripts"])

    def test_missing_dependency(self) -> None:
        """Exit 6 must precede any attempt to download data."""
        with patch.dict(sys.modules, {"jsonschema": None}):
            report = self.command("search", "AI", status=6)
        self.assertIn("jsonschema", report["error"])
        self.requests.assert_not_called()

    def test_invalid_rules(self) -> None:
        """Refuse to show records when installed data fails validation."""
        self.command("update")
        (self.data.RULES_DIR / self.data.RULES_FILE).write_text("{}", encoding="utf-8")
        report = self.command("show", "rules", status=7)
        self.assertEqual(report["status"], "invalid")
        self.assertNotIn("rules", report)

    def test_failed_marketplace_install(self) -> None:
        """Keep both previous datasets when the second staging operation fails."""
        self.command("update")
        with patch.object(self.data.MarketplaceInstaller, "install", side_effect=OSError("copy")):
            self.command("update", "--release", "TEST.v2", status=5)
        self.assertEqual(self.command("show", "rules")["info"]["version"], "1")
        self.assertEqual(self.command("search", "AI")["marketplace"]["count"], 1)

    def test_failed_publish_restores_previous_pair(self) -> None:
        """Exercise rollback after the old directory has already been moved."""
        self.command("update")
        rename = Path.rename

        def fail_publish(source: Path, target: Path) -> Path:
            if target == self.data.DATA_DIR and source.name == "fedramp":
                raise OSError("rename")
            return rename(source, target)

        with patch.object(Path, "rename", fail_publish):
            self.command("update", "--release", "TEST.v2", status=5)
        self.assertEqual(self.command("show", "rules")["info"]["version"], "1")
        self.assertEqual(self.command("search", "AI")["marketplace"]["count"], 1)
        self.assertEqual(list(self.data.DATA_DIR.parent.iterdir()), [self.data.DATA_DIR])
