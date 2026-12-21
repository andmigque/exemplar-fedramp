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
        """Load a fresh copy so no test can replace installed user data.

        Args:
            None.

        Returns:
            Nothing.

        Raises:
            AssertionError: If the scripts refer to another installation.
            OSError: If the test directory cannot be prepared.
        """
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
        self.schema = {"type": "object", "required": ["info", "FRD"]}
        product = {"serviceIdentification": {"fedRampPackageId": "X", "serviceName": "AI"}}
        self.marketplace = {
            classes.PRODUCTS_FILE: {"data": {"frc-cso-pkg": [product]}},
            classes.CHANGELOG_FILE: {"data": {"certprocessstatuschangelog": []}},
        }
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
        """Supply the requested release or Marketplace fixture.

        Args:
            url: The address requested by the downloader.

        Returns:
            A local response with metadata or an archive.

        Raises:
            AssertionError: If the request has no fixture.
        """
        data = self.data
        if url == data.RULES_LATEST_URL:
            return io.BytesIO(b'{"info":{"version":"1","meta":{"baseline":"TEST"}}}')
        if url == data.MARKETPLACE_URL:
            return self.archive(self.marketplace)
        for version, word in (("1", "Alpha"), ("2", "Beta")):
            if url == data.RULES_RELEASE_URL.format(name="TEST.v" + version):
                return self.archive({
                    data.RULES_FILE: {
                        "info": {"version": version, "meta": {"baseline": "TEST"}},
                        "FRD": {"data": {"all": {"FRD-ABC": {"definition": word + " AI"}}}},
                    },
                    data.SCHEMA_FILE: self.schema,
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

    def installed_files(self) -> dict[Path, bytes]:
        """Capture the installed pair for checks after a failed command.

        Args:
            None.

        Returns:
            Each installed path and its exact contents.

        Raises:
            OSError: If a file cannot be read.
        """
        return {
            path: path.read_bytes()
            for path in self.data.DATA_DIR.rglob("*") if path.is_file()
        }

    def test_update_during_reads(self) -> None:
        """Reject a replacement between reading metadata and reading documents.

        Args:
            None.

        Returns:
            Nothing.

        Raises:
            AssertionError: If search or show publishes data from mixed installations.
        """
        snapshot = self.data.InstalledData.snapshot

        def replace_pair():
            """Publish a new release just after reading the old snapshot.

            Args:
                None.

            Returns:
                The original snapshot.

            Raises:
                AssertionError: If the interleaved update fails.
            """
            original = snapshot()
            with patch.object(self.data.InstalledData, "snapshot", snapshot):
                self.command("update", "--release", "TEST.v2")
            return original

        for args in (("search", "Beta"), ("show", "rules"), ("show", "marketplace")):
            with self.subTest(args=args):
                self.command("update", "--release", "TEST.v1")
                with patch.object(self.data.InstalledData, "snapshot", side_effect=replace_pair):
                    report = self.command(*args, status=5)
                self.assertIn("Retry", report["error"])
                self.assertFalse({"release", "snapshot", "rules", "marketplace"} & report.keys())
                self.assertEqual(self.command("show", "rules")["info"]["version"], "2")

    def test_update_after_reads(self) -> None:
        """Search the original validated inputs if an update starts during matching.

        Args:
            None.

        Returns:
            Nothing.

        Raises:
            AssertionError: If either search picks up replacement data.
        """
        original = self.command("search", "Beta")
        search = self.data.RulesSearch.search
        product = self.marketplace[self.data.PRODUCTS_FILE]["data"]["frc-cso-pkg"][0]
        product["serviceIdentification"]["serviceName"] = "Beta"

        def replace_pair(*args):
            """Replace both datasets before the first search can return.

            Args:
                *args: Arguments supplied to the rules search.

            Returns:
                The search results from the original inputs.

            Raises:
                AssertionError: If the interleaved update fails.
            """
            self.command("update", "--release", "TEST.v2")
            return search(*args)

        with patch.object(self.data.RulesSearch, "search", side_effect=replace_pair):
            self.assertEqual(self.command("search", "Beta"), original)
        current = self.command("search", "Beta")
        self.assertEqual(current["release"]["name"], "TEST.v2")
        self.assertEqual(current["rules"]["count"], 1)
        self.assertEqual(current["marketplace"]["count"], 1)

    def test_incomplete_installation(self) -> None:
        """Protect a pinned release when either or both records disappear.

        Args:
            None.

        Returns:
            Nothing.

        Raises:
            AssertionError: If search downloads or changes any data.
        """
        release = self.data.RULES_DIR / self.data.RELEASE_RECORD_FILE
        snapshot = self.data.MARKETPLACE_DIR / self.data.SNAPSHOT_RECORD_FILE
        for missing in ((release,), (snapshot,), (release, snapshot)):
            with self.subTest(missing=missing):
                self.command("update", "--release", "TEST.v2")
                for path in missing:
                    path.unlink()
                previous = self.installed_files()
                self.requests.reset_mock()
                report = self.command("search", "AI", status=5)
                self.assertIn("update", report["error"])
                self.requests.assert_not_called()
                self.assertEqual(self.installed_files(), previous)

    def test_empty_installation(self) -> None:
        """Let the first search populate an existing empty data directory.

        Args:
            None.

        Returns:
            Nothing.

        Raises:
            AssertionError: If the first search fails to install the release.
        """
        self.data.DATA_DIR.mkdir(parents=True)
        self.assertEqual(self.command("search", "AI")["release"]["name"], "TEST.v1")

    def test_gap_during_replacement(self) -> None:
        """Keep first-search installation out of the gap between renames.

        Args:
            None.

        Returns:
            Nothing.

        Raises:
            AssertionError: If search downloads data during publication.
        """
        self.command("update")
        self.data.DATA_DIR.rename(self.data.BACKUP_DIR)
        self.requests.reset_mock()
        self.command("search", "AI", status=5)
        self.requests.assert_not_called()
        self.assertTrue(self.data.BACKUP_DIR.exists())

    def test_missing_marketplace_collections(self) -> None:
        """Reject malformed exports during staging and installed searches.

        Args:
            None.

        Returns:
            Nothing.

        Raises:
            AssertionError: If a bad export changes the pair or yields results.
        """
        self.command("update")
        previous = self.installed_files()
        for name, document in tuple(self.marketplace.items()):
            key = next(iter(document["data"]))
            path = self.data.MARKETPLACE_DIR / name
            for broken in ({}, {"data": []}, {"data": {}}, {"data": {key: {}}}):
                with self.subTest(name=name, broken=broken):
                    with patch.dict(self.marketplace, {name: broken}):
                        report = self.command("update", "--release", "TEST.v2", status=5)
                    self.assertIn(key, report["error"])
                    self.assertEqual(self.installed_files(), previous)
                    path.write_text(json.dumps(broken), encoding="utf-8")
                    try:
                        self.assertIn(key, self.command("search", "AI", status=5)["error"])
                        if name == self.data.PRODUCTS_FILE:
                            self.command("show", "marketplace", status=5)
                    finally:
                        path.write_bytes(previous[path])

    def test_empty_marketplace_collections(self) -> None:
        """Distinguish a valid empty export from a missing collection.

        Args:
            None.

        Returns:
            Nothing.

        Raises:
            AssertionError: If a valid empty export fails or invents matches.
        """
        self.marketplace[self.data.PRODUCTS_FILE]["data"]["frc-cso-pkg"] = []
        self.assertEqual(self.command("search", "AI")["marketplace"]["count"], 0)
        self.assertEqual(
            self.command("show", "marketplace"), self.marketplace[self.data.PRODUCTS_FILE]
        )

    def test_punctuation_only_search(self) -> None:
        """Reject empty normalized terms before any installation.

        Args:
            None.

        Returns:
            Nothing.

        Raises:
            AssertionError: If the CLI installs data or fails to report usage.
        """
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(sys, "argv", ["fedramp_cli.py", "search", "!!!", "___, …"]):
            with (
                redirect_stdout(stdout),
                redirect_stderr(stderr),
                self.assertRaises(SystemExit) as error,
            ):
                self.cli.main()
        self.assertEqual(error.exception.code, 2)
        self.assertIn("usage:", stderr.getvalue())
        self.assertEqual(stdout.getvalue(), "")
        self.requests.assert_not_called()
        self.assertFalse(self.data.DATA_DIR.exists())

    def test_mixed_search(self) -> None:
        """Ignore punctuation-only terms and preserve the original stable ID.

        Args:
            None.

        Returns:
            Nothing.

        Raises:
            AssertionError: If punctuation broadens the search or alters its terms.
        """
        expected = self.command("search", "FRD-ABC")
        self.assertEqual(expected["rules"]["count"], 1)
        self.assertEqual(expected["marketplace"]["count"], 0)
        self.assertEqual(expected["terms"], ["FRD-ABC"])
        self.assertEqual(self.command("search", "!!!, FRD-ABC", "_"), expected)

    def test_malformed_schema(self) -> None:
        """Report unusable staged and installed schemas as data errors.

        Args:
            None.

        Returns:
            Nothing.

        Raises:
            AssertionError: If a failed update replaces data or a read succeeds.
        """
        self.command("update")
        previous = self.installed_files()
        self.schema = {"type": "invalid"}
        report = self.command("update", "--release", "TEST.v2", status=5)
        self.assertEqual(report["status"], "failed")
        self.assertIn(self.data.SCHEMA_FILE, report["error"])
        self.assertEqual(self.installed_files(), previous)
        path = self.data.RULES_DIR / self.data.SCHEMA_FILE
        path.write_text(json.dumps(self.schema), encoding="utf-8")
        for args in (("show", "rules"), ("search", "AI")):
            with self.subTest(args=args):
                report = self.command(*args, status=5)
                self.assertEqual(report["status"], "failed")
                self.assertIn(self.data.SCHEMA_FILE, report["error"])
                self.assertNotIn("rules", report)
        path.write_text('{"$ref": "#/$defs/missing"}', encoding="utf-8")
        self.assertIn(self.data.SCHEMA_FILE, self.command("show", "rules", status=5)["error"])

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
