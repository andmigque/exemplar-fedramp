"""Install and search the FedRAMP Consolidated Rules and the FedRAMP Marketplace.

The script installs a published rules release and a Marketplace data snapshot
under config/fedramp, validates the rules against their schema, and searches
both with plain-text terms. Every run prints one JSON object to standard
output, except `show`, which prints the requested document itself.

    python scripts/fedramp_cli.py search "AI" "Artificial Intelligence" "20x"
    python scripts/fedramp_cli.py update --release 2026.11.02.01
    python scripts/fedramp_cli.py show rules
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import shutil
import sys
import urllib.error
import urllib.request
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_REJECTED = 4
EXIT_FAILED = 5
EXIT_MISSING_DEPENDENCY = 6
EXIT_INVALID = 7

try:
    from jsonschema import Draft202012Validator
except ImportError as error:
    # Printed here, outside main: the import fails before main is defined, so
    # main cannot report it. The report keeps the JSON-on-stdout contract.
    _INSTALL = "python -m venv .venv && source .venv/bin/activate && pip install jsonschema"
    print(f"jsonschema is missing ({error}). Install it: {_INSTALL}", file=sys.stderr)
    print(json.dumps({
        "status": "failed",
        "error": f"jsonschema is missing ({error}). From the skill folder, run: {_INSTALL}",
    }, indent=2))
    sys.exit(EXIT_MISSING_DEPENDENCY)

SKILL_ROOT = Path(__file__).resolve().parent.parent
RULES_DIR = SKILL_ROOT / "config" / "fedramp" / "rules"
MARKETPLACE_DIR = SKILL_ROOT / "config" / "fedramp" / "marketplace"
GENERATED_RULES_DIR = SKILL_ROOT / "generated" / "fedramp" / "rules"
GENERATED_MARKETPLACE_DIR = SKILL_ROOT / "generated" / "fedramp" / "marketplace"

RULES_FILE = "fedramp-consolidated-rules.json"
SCHEMA_FILE = "fedramp-consolidated-rules.schema.json"
PRODUCTS_FILE = "fedramp-frc-cso-pkg.json"
CHANGELOG_FILE = "fedramp-status-changelog.json"
RELEASE_RECORD_FILE = "release.json"
SNAPSHOT_RECORD_FILE = "snapshot.json"
MINIFIED_SUFFIX = ".min.json"

RULES_RELEASE_URL = (
    "https://github.com/FedRAMP/rules/releases/download/{name}/fedramp-consolidated-rules-{name}.zip"
)
# The moving 2026 tag follows the newest published release (FedRAMP/rules README).
RULES_LATEST_URL = "https://raw.githubusercontent.com/FedRAMP/rules/2026/fedramp-consolidated-rules.json"
MARKETPLACE_URL = (
    "https://codeload.github.com/FedRAMP/marketplace-fedramp-gov-data/zip/refs/heads/main"
)
USER_AGENT = "exemplar-fedramp"
DOWNLOAD_TIMEOUT_SECONDS = 120

NO_PUBLISHED_STATUS = "No published status"
FUZZY_CUTOFF = 0.85
FUZZY_MIN_LENGTH = 5
SCHEMA_ERRORS_SHOWN = 3
# Definition, rule, indicator, and control IDs: FRD-ACV, AFC-FRP-VRE, KSI-CED-RAT, AC-06-01.
STABLE_ID = re.compile(r"^[A-Z]{2,3}(?:-[A-Z0-9]{2,3}){1,2}$")
DOCUMENTS = {"rules": RULES_DIR / RULES_FILE, "marketplace": MARKETPLACE_DIR / PRODUCTS_FILE}


@dataclass(frozen=True)
class ReleaseRecord:
    """The installed FedRAMP Consolidated Rules release.

    name is the release tag: baseline + ".v" + version for CR releases, or the
    dated version for historical releases, which have no baseline.

    >>> ReleaseRecord(name="CR26.v33", baseline="CR26", version="33",
    ...     last_updated="2026-12-03", source_url="https://example.test/r.zip",
    ...     files=("fedramp-consolidated-rules.json",)).name
    'CR26.v33'
    """

    name: str
    baseline: str
    version: str
    last_updated: str
    source_url: str
    files: tuple[str, ...]


@dataclass(frozen=True)
class SnapshotRecord:
    """The installed FedRAMP Marketplace data snapshot.

    >>> SnapshotRecord(source_url="https://example.test/m.zip", commit="abc",
    ...     products_exported="2026-12-13T05:01:57.873Z",
    ...     changelog_exported="2026-12-13T20:59:31.791Z",
    ...     files=("fedramp-frc-cso-pkg.json",)).commit
    'abc'
    """

    source_url: str
    commit: str
    products_exported: str
    changelog_exported: str
    files: tuple[str, ...]


@dataclass(frozen=True)
class OccurrenceRecord:
    """One line of the rules file that holds at least one search term.

    >>> OccurrenceRecord(line_number=12, json_path="KSI.CED.indicators.KSI-CED-RAT",
    ...     line='"KSI-CED-RAT": {', terms=("KSI-CED-RAT",)).line_number
    12
    """

    line_number: int
    json_path: str
    line: str
    terms: tuple[str, ...]


@dataclass(frozen=True)
class RuleMatchRecord:
    """Every occurrence inside one definition, rule, indicator, control, or section.

    stable_id is empty for occurrences outside any ID, such as release metadata.

    >>> RuleMatchRecord(stable_id="KSI-CED-RAT", json_path="KSI.CED.indicators.KSI-CED-RAT",
    ...     terms=("KSI-CED-RAT",), occurrences=()).stable_id
    'KSI-CED-RAT'
    """

    stable_id: str
    json_path: str
    terms: tuple[str, ...]
    occurrences: tuple[OccurrenceRecord, ...]


@dataclass(frozen=True)
class StatusChangeRecord:
    """One certification status change from the Marketplace change log.

    >>> StatusChangeRecord(from_status="FedRAMP In Process", to_status="FedRAMP Certified",
    ...     transition_date="2026-09-18T20:00:00.000Z", recorded_date="2026-09-19T00:00:00.000Z",
    ...     cert_type="20x", cert_path="Program", cert_class="Class B").to_status
    'FedRAMP Certified'
    """

    from_status: str
    to_status: str
    transition_date: str
    recorded_date: str
    cert_type: str
    cert_path: str
    cert_class: str


@dataclass(frozen=True)
class OfferingRecord:
    """One Marketplace cloud service offering that holds at least one search term.

    entry_index is the offering's position in the product file, so an offering
    listed twice appears twice. certification_status is the newest status in
    the change log, or NO_PUBLISHED_STATUS when the change log has none.

    >>> OfferingRecord(entry_index=0, package_id="FR0000000000", provider_name="Example",
    ...     service_name="Example Cloud", certification_type="20x",
    ...     business_categories=("Artificial Intelligence (AI)",),
    ...     certification_status="FedRAMP Certified", status_date="2026-09-18T20:00:00.000Z",
    ...     certification_path="Program", certification_class="Class B",
    ...     certified_services=(), status_changes=(), terms=("AI",),
    ...     fields=("business_category",)).certification_status
    'FedRAMP Certified'
    """

    entry_index: int
    package_id: str
    provider_name: str
    service_name: str
    certification_type: str
    business_categories: tuple[str, ...]
    certification_status: str
    status_date: str
    certification_path: str
    certification_class: str
    certified_services: tuple[str, ...]
    status_changes: tuple[StatusChangeRecord, ...]
    terms: tuple[str, ...]
    fields: tuple[str, ...]


@dataclass(frozen=True)
class SectionRecord:
    """The matches from one source and the number of occurrences they hold.

    >>> SectionRecord(count=0, matches=())
    SectionRecord(count=0, matches=())
    """

    count: int
    matches: tuple[RuleMatchRecord, ...] | tuple[OfferingRecord, ...]


@dataclass(frozen=True)
class CommandRecord:
    """The command line, converted to typed values.

    release is empty when update installs the newest release. document is
    empty unless the action is show.

    >>> CommandRecord(action="search", terms=("AI",), release="", document="").terms
    ('AI',)
    """

    action: str
    terms: tuple[str, ...]
    release: str
    document: str


class DownloadError(Exception):
    """Raised when a release or snapshot cannot be downloaded.

    Attributes:
        status: The HTTP status code, or 0 when no response arrived.
    """

    def __init__(self, message: str, status: int):
        """Store the message and the HTTP status.

        Args:
            message: What failed to download, and why.
            status: The HTTP status code, or 0 when no response arrived.

        Raises:
            Nothing.
        """
        super().__init__(message)
        self.status = status


class UnknownReleaseError(Exception):
    """Raised when FedRAMP has published no rules release with the requested name."""


class ArchiveError(Exception):
    """Raised when a downloaded ZIP is unreadable or lacks the files the skill needs."""


class InstallationError(Exception):
    """Raised when installed data is missing, unreadable, or cannot be written."""


class SchemaError(Exception):
    """Raised when the rules fail validation against their schema."""


class Downloader:
    """Fetch files from FedRAMP's GitHub publications."""

    @staticmethod
    def fetch(url: str, destination: Path) -> Path:
        """Download a URL to a file, replacing the file only after the download completes.

        Args:
            url: The address to download.
            destination: The file to write.

        Returns:
            The destination path.

        Raises:
            DownloadError: If the server refuses the request or the network
                fails. The original error is chained as the cause.
        """
        destination.parent.mkdir(parents=True, exist_ok=True)
        partial = destination.with_name(f".{destination.name}.partial")
        try:
            with Downloader._open(url) as response, partial.open("wb") as file:
                shutil.copyfileobj(response, file)
            partial.replace(destination)
        except urllib.error.HTTPError as error:
            partial.unlink(missing_ok=True)
            raise DownloadError(f"Cannot download {url}: HTTP {error.code}", error.code) from error
        except (urllib.error.URLError, OSError) as error:
            partial.unlink(missing_ok=True)
            raise DownloadError(f"Cannot download {url}: {error}", 0) from error
        return destination

    @staticmethod
    def read_json(url: str) -> dict:
        """Download a URL and parse it as JSON.

        Args:
            url: The address of a JSON document.

        Returns:
            The parsed document.

        Raises:
            DownloadError: If the request fails or the body is not JSON. The
                original error is chained as the cause.
        """
        try:
            with Downloader._open(url) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            raise DownloadError(f"Cannot download {url}: HTTP {error.code}", error.code) from error
        except (urllib.error.URLError, OSError, json.JSONDecodeError) as error:
            raise DownloadError(f"Cannot download {url}: {error}", 0) from error

    # Private because fetch() and read_json() own the error handling for every request.
    @staticmethod
    def _open(url: str):
        """Open a URL with the skill's User-Agent and timeout.

        Args:
            url: The address to open.

        Returns:
            The open HTTP response.

        Raises:
            urllib.error.URLError: If the request fails; callers convert it.
        """
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        return urllib.request.urlopen(request, timeout=DOWNLOAD_TIMEOUT_SECONDS)


class Archive:
    """Unpack downloaded ZIPs and find the files inside them."""

    @staticmethod
    def unpack(zip_path: Path, destination: Path) -> str:
        """Extract a ZIP into a fresh directory and return its comment.

        GitHub branch archives carry the commit ID as the ZIP comment.

        Args:
            zip_path: The ZIP to extract.
            destination: The directory to extract into; an existing one is replaced.

        Returns:
            The ZIP comment as text, empty when the ZIP has none.

        Raises:
            ArchiveError: If the file is not a readable ZIP. The original
                error is chained as the cause.
        """
        shutil.rmtree(destination, ignore_errors=True)
        try:
            with zipfile.ZipFile(zip_path) as archive:
                # extractall drops absolute paths and ".." parts, so every member
                # stays inside destination.
                archive.extractall(destination)
                return archive.comment.decode("ascii", errors="replace")
        except (zipfile.BadZipFile, OSError) as error:
            raise ArchiveError(f"Cannot unpack {zip_path}: {error}") from error

    @staticmethod
    def locate(root: Path, filename: str) -> Path:
        """Return the shallowest file with this name under root.

        Release ZIPs keep their files at the archive root or under one version
        directory, so the shallowest match is the release's own copy.

        Args:
            root: The extracted archive.
            filename: The file name to find.

        Returns:
            The path of the shallowest match.

        Raises:
            ArchiveError: If no file has that name.
        """
        matches = sorted(root.rglob(filename), key=lambda path: len(path.parts))
        if not matches:
            raise ArchiveError(f"{filename} is missing from the archive unpacked at {root}")
        return matches[0]


class ConfigDirectory:
    """Replace an installed config directory in one step."""

    @staticmethod
    def replace(target: Path, copies: dict[str, Path], record_name: str, record: dict) -> None:
        """Build the new directory beside the target, then swap it in.

        A failed copy leaves the previous installation in place.

        Args:
            target: The config directory to replace.
            copies: Each destination path relative to target, mapped to its source file.
            record_name: The file name of the installation record.
            record: The installation record, written as JSON.

        Raises:
            InstallationError: If a copy or the swap fails. The original
                OSError is chained as the cause.
        """
        staging = target.with_name(f".{target.name}.partial")
        try:
            shutil.rmtree(staging, ignore_errors=True)
            for relative, source in copies.items():
                destination = staging / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, destination)
            record_text = json.dumps(record, indent=2) + "\n"
            (staging / record_name).write_text(record_text, encoding="utf-8")
            shutil.rmtree(target, ignore_errors=True)
            staging.replace(target)
        except OSError as error:
            shutil.rmtree(staging, ignore_errors=True)
            raise InstallationError(f"Cannot install into {target}: {error}") from error


class RulesInstaller:
    """Download, unpack, and install a FedRAMP Consolidated Rules release."""

    @staticmethod
    def stage(name: str) -> tuple[str, Path]:
        """Download and unpack a release without touching the installed one.

        Args:
            name: The release tag, such as CR26.v33 or 2026.11.02.01; empty
                for the newest release.

        Returns:
            The release name and the directory that holds its rules file.

        Raises:
            UnknownReleaseError: If FedRAMP published no release with that name.
            DownloadError: If the download fails for any other reason.
            ArchiveError: If the ZIP is unreadable or lacks the rules or schema.
        """
        name = name or RulesInstaller._latest_name()
        url = RULES_RELEASE_URL.format(name=name)
        zip_path = GENERATED_RULES_DIR / f"fedramp-consolidated-rules-{name}.zip"
        try:
            Downloader.fetch(url, zip_path)
        except DownloadError as error:
            if error.status == 404:
                raise UnknownReleaseError(
                    f"FedRAMP has published no rules release named {name}; "
                    "see https://github.com/FedRAMP/rules/releases"
                ) from error
            raise
        unpacked = GENERATED_RULES_DIR / name
        Archive.unpack(zip_path, unpacked)
        root = Archive.locate(unpacked, RULES_FILE).parent
        Archive.locate(root, SCHEMA_FILE)
        return name, root

    @staticmethod
    def install(name: str, root: Path) -> ReleaseRecord:
        """Copy the release's formatted JSON into config/fedramp/rules and record it.

        Every formatted JSON file is copied with its folder, such as 20x/ and
        rev5/; every minified copy is discarded.

        Args:
            name: The release name.
            root: The unpacked release directory from stage().

        Returns:
            The installed release.

        Raises:
            InstallationError: If the rules cannot be read or the copy fails.
        """
        copies = {
            path.relative_to(root).as_posix(): path
            for path in sorted(root.rglob("*.json"))
            if not path.name.endswith(MINIFIED_SUFFIX)
        }
        info = InstalledData.read_json(root / RULES_FILE).get("info", {})
        record = ReleaseRecord(
            name=name,
            baseline=str(info.get("meta", {}).get("baseline", "")),
            version=str(info.get("version", "")),
            last_updated=str(info.get("last_updated", "")),
            source_url=RULES_RELEASE_URL.format(name=name),
            files=tuple(copies),
        )
        ConfigDirectory.replace(RULES_DIR, copies, RELEASE_RECORD_FILE, asdict(record))
        return record

    # Private because stage() is the one caller that needs the newest name.
    @staticmethod
    def _latest_name() -> str:
        """Return the name of the newest published release.

        The name is the baseline, ".v", and the version recorded in the rules
        file at the moving 2026 tag, such as CR26.v33.

        Returns:
            The newest release name.

        Raises:
            DownloadError: If the rules file at the 2026 tag cannot be read.
            UnknownReleaseError: If that file records no version.
        """
        info = Downloader.read_json(RULES_LATEST_URL).get("info", {})
        version = str(info.get("version", ""))
        baseline = str(info.get("meta", {}).get("baseline", ""))
        if not version:
            raise UnknownReleaseError(f"{RULES_LATEST_URL} records no info.version")
        return f"{baseline}.v{version}" if baseline else version


class MarketplaceInstaller:
    """Download, unpack, and install the FedRAMP Marketplace data snapshot."""

    @staticmethod
    def stage() -> tuple[str, Path]:
        """Download and unpack the current snapshot without touching the installed one.

        Returns:
            The snapshot's commit ID and the directory that holds its product file.

        Raises:
            DownloadError: If the download fails.
            ArchiveError: If the ZIP is unreadable or lacks the product file
                or the status change log.
        """
        zip_path = GENERATED_MARKETPLACE_DIR / "marketplace-fedramp-gov-data-main.zip"
        Downloader.fetch(MARKETPLACE_URL, zip_path)
        unpacked = GENERATED_MARKETPLACE_DIR / "marketplace-fedramp-gov-data-main"
        commit = Archive.unpack(zip_path, unpacked)
        root = Archive.locate(unpacked, PRODUCTS_FILE).parent
        Archive.locate(root, CHANGELOG_FILE)
        return commit, root

    @staticmethod
    def install(commit: str, root: Path) -> SnapshotRecord:
        """Copy the product file and status change log into config/fedramp/marketplace.

        These are the two files the Marketplace data dictionary names for
        products and certification status changes.

        Args:
            commit: The snapshot's commit ID from stage().
            root: The unpacked snapshot directory from stage().

        Returns:
            The installed snapshot.

        Raises:
            InstallationError: If a file cannot be read or the copy fails.
        """
        copies = {PRODUCTS_FILE: root / PRODUCTS_FILE, CHANGELOG_FILE: root / CHANGELOG_FILE}
        record = SnapshotRecord(
            source_url=MARKETPLACE_URL,
            commit=commit,
            products_exported=MarketplaceInstaller._exported(root / PRODUCTS_FILE),
            changelog_exported=MarketplaceInstaller._exported(root / CHANGELOG_FILE),
            files=tuple(copies),
        )
        ConfigDirectory.replace(MARKETPLACE_DIR, copies, SNAPSHOT_RECORD_FILE, asdict(record))
        return record

    # Private because only install() records export times.
    @staticmethod
    def _exported(path: Path) -> str:
        """Return the export timestamp a Marketplace file records in its metadata.

        Args:
            path: A Marketplace export file.

        Returns:
            metadata.export_timestamp, or an empty string when the file has none.

        Raises:
            InstallationError: If the file cannot be read as JSON.
        """
        return str(InstalledData.read_json(path).get("metadata", {}).get("export_timestamp", ""))


class InstalledData:
    """Read what update installed under config/fedramp."""

    @staticmethod
    def present() -> bool:
        """Return whether both installation records exist.

        Returns:
            True when the rules release and the Marketplace snapshot are installed.

        Raises:
            Nothing.
        """
        return (RULES_DIR / RELEASE_RECORD_FILE).is_file() and (
            MARKETPLACE_DIR / SNAPSHOT_RECORD_FILE
        ).is_file()

    @staticmethod
    def release() -> ReleaseRecord:
        """Return the installed rules release.

        Returns:
            The release record update wrote.

        Raises:
            InstallationError: If the record is missing or malformed.
        """
        data = InstalledData.read_json(RULES_DIR / RELEASE_RECORD_FILE)
        try:
            return ReleaseRecord(**{**data, "files": tuple(data["files"])})
        except (KeyError, TypeError) as error:
            raise InstallationError(f"Malformed {RELEASE_RECORD_FILE}; run update") from error

    @staticmethod
    def snapshot() -> SnapshotRecord:
        """Return the installed Marketplace snapshot.

        Returns:
            The snapshot record update wrote.

        Raises:
            InstallationError: If the record is missing or malformed.
        """
        data = InstalledData.read_json(MARKETPLACE_DIR / SNAPSHOT_RECORD_FILE)
        try:
            return SnapshotRecord(**{**data, "files": tuple(data["files"])})
        except (KeyError, TypeError) as error:
            raise InstallationError(f"Malformed {SNAPSHOT_RECORD_FILE}; run update") from error

    @staticmethod
    def read_json(path: Path) -> dict:
        """Parse a JSON file that holds an object.

        Args:
            path: The file to read.

        Returns:
            The parsed object.

        Raises:
            InstallationError: If the file is missing, unreadable, or not a
                JSON object. The original error is chained as the cause.
        """
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
            raise InstallationError(f"Cannot read {path}: {error}") from error
        if not isinstance(data, dict):
            raise InstallationError(f"{path} does not hold a JSON object")
        return data


class SchemaValidator:
    """Validate the rules against their JSON Schema (Draft 2020-12)."""

    @staticmethod
    def validate(rules_path: Path, schema_path: Path) -> None:
        """Accept the rules, or raise the first schema violations.

        Args:
            rules_path: The consolidated rules file.
            schema_path: The schema shipped in the same release.

        Raises:
            SchemaError: If the rules violate the schema.
            InstallationError: If either file cannot be read.
        """
        rules = InstalledData.read_json(rules_path)
        schema = InstalledData.read_json(schema_path)
        errors = sorted(
            Draft202012Validator(schema).iter_errors(rules),
            key=lambda error: [str(part) for part in error.path],
        )
        if errors:
            shown = "; ".join(
                f"{'.'.join(str(part) for part in error.path) or '(root)'}: {error.message}"
                for error in errors[:SCHEMA_ERRORS_SHOWN]
            )
            noun = "violation" if len(errors) == 1 else "violations"
            raise SchemaError(f"{rules_path.name} has {len(errors)} schema {noun}: {shown}")


class TermMatcher:
    """Match plain-text terms against text, tolerating case, punctuation, and small typos.

    Text and terms are compared after normalize(): case folded, and every run
    of punctuation or spaces turned into one space. A term matches whole
    words only, so "AI" matches "(AI)" and skips "maintain". A word of
    FUZZY_MIN_LENGTH or more characters also matches vocabulary words at
    least FUZZY_CUTOFF similar to it, so "inteligence" matches "intelligence".

    >>> TermMatcher(("AI", "artificial intelligence"), "Artificial-Intelligence (AI)").hits(
    ...     "Artificial Intelligence (AI)")
    ('AI', 'artificial intelligence')
    >>> TermMatcher(("AI",), "maintain").hits("maintain")
    ()
    """

    def __init__(self, terms: tuple[str, ...], corpus: str):
        """Compile one pattern per term against the words of the corpus.

        Args:
            terms: The search terms, as the user typed them.
            corpus: All text that will be searched; its words are the
                vocabulary for typo tolerance.

        Raises:
            Nothing.
        """
        vocabulary = sorted(set(self.normalize(corpus).split()))
        self._patterns = tuple(
            (term, re.compile(self._pattern(term, vocabulary))) for term in terms
        )

    @staticmethod
    def normalize(text: str) -> str:
        """Return text case folded, with punctuation and spaces collapsed to single spaces.

        Args:
            text: Any text.

        Returns:
            The normalized text.

        Raises:
            Nothing.

        >>> TermMatcher.normalize("Artificial-Intelligence (AI)")
        'artificial intelligence ai '
        """
        return re.sub(r"[\W_]+", " ", text.casefold())

    def hits(self, text: str) -> tuple[str, ...]:
        """Return the terms that appear in the text, in the order the user gave them.

        Args:
            text: The text to test.

        Returns:
            Every term that matches; empty when none does.

        Raises:
            Nothing.
        """
        normalized = self.normalize(text)
        return tuple(term for term, pattern in self._patterns if pattern.search(normalized))

    # Private because the pattern format is an internal detail of hits().
    @staticmethod
    def _pattern(term: str, vocabulary: list[str]) -> str:
        """Return a whole-word regular expression for a term and its close spellings.

        Args:
            term: One search term.
            vocabulary: The normalized words of the corpus.

        Returns:
            A pattern for normalized text.

        Raises:
            Nothing.
        """
        words = []
        for word in TermMatcher.normalize(term).split():
            spellings = {word}
            if len(word) >= FUZZY_MIN_LENGTH:
                spellings.update(
                    difflib.get_close_matches(word, vocabulary, n=10, cutoff=FUZZY_CUTOFF)
                )
            longest_first = sorted(spellings, key=len, reverse=True)
            words.append("(?:" + "|".join(map(re.escape, longest_first)) + ")")
        return r"(?<!\w)" + " ".join(words) + r"(?!\w)"


class RulesSearch:
    """Find search terms in the installed FedRAMP Consolidated Rules."""

    @staticmethod
    def search(terms: tuple[str, ...]) -> SectionRecord:
        """Return every line that holds a term, grouped by the ID that contains it.

        The rules file is read once. Each line keeps its line number and JSON
        path, and each group keeps the stable ID that FedRAMP's AGENTS.md
        asks every finding to cite. Groups that hit more terms come first.

        Args:
            terms: The search terms.

        Returns:
            The total number of matching lines and the matches.

        Raises:
            InstallationError: If the rules file cannot be read.
        """
        try:
            text = (RULES_DIR / RULES_FILE).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            raise InstallationError(f"Cannot read {RULES_FILE}: {error}") from error
        matcher = TermMatcher(terms, text)
        lines = text.split("\n")
        paths = RulesSearch._line_paths(text)
        groups: dict[tuple[str, ...], list[OccurrenceRecord]] = {}
        for number, (line, path) in enumerate(zip(lines, paths, strict=True), 1):
            hit = matcher.hits(line)
            if hit:
                groups.setdefault(RulesSearch._group(path), []).append(
                    OccurrenceRecord(number, ".".join(path), line.strip(), hit)
                )
        matches = [
            RulesSearch._match(group, occurrences, terms)
            for group, occurrences in groups.items()
        ]
        matches.sort(key=lambda match: len(match.terms), reverse=True)
        return SectionRecord(count=sum(len(m.occurrences) for m in matches), matches=tuple(matches))

    # Private because it reads one layout, formatted JSON, that only search() passes it.
    @staticmethod
    def _line_paths(text: str) -> list[tuple[str, ...]]:
        """Return the JSON path of every line of a formatted JSON document.

        A line's path is the key it declares, or the container it sits in.

        Args:
            text: Formatted JSON, one key or value per line.

        Returns:
            One path per line, each a tuple of keys and "[index]" parts.

        Raises:
            Nothing: text outside strings and brackets is skipped.
        """
        tokens = re.compile(r'"(?:[^"\\]|\\.)*"|[{}\[\],\n]')
        # Each frame is [kind, key or index, expecting a key]; kind is "{" or "[".
        stack: list[list] = []
        paths = []
        line_path = RulesSearch._path(stack)
        for token in tokens.finditer(text):
            value = token.group()
            frame = stack[-1] if stack else ["", "", False]
            if value == "\n":
                paths.append(line_path)
                line_path = RulesSearch._path(stack)
            elif value == "{":
                stack.append(["{", "", True])
            elif value == "[":
                stack.append(["[", 0, False])
            elif value in "}]":
                stack.pop()
            elif value == "," and frame[0] == "[":
                frame[1] += 1
            elif value == ",":
                frame[2] = True
            elif frame[0] == "{" and frame[2]:
                frame[1], frame[2] = json.loads(value), False
                line_path = RulesSearch._path(stack)
        paths.append(line_path)
        return paths

    # Private because the frame layout belongs to _line_paths().
    @staticmethod
    def _path(stack: list[list]) -> tuple[str, ...]:
        """Return the JSON path that a stack of open containers describes.

        Args:
            stack: The open containers from _line_paths(), outermost first.

        Returns:
            The keys of open objects, with "[index]" appended for open arrays.

        Raises:
            Nothing.

        >>> RulesSearch._path([["{", "KSI", False], ["{", "CED", False]])
        ('KSI', 'CED')
        >>> RulesSearch._path([["{", "items", False], ["[", 2, False]])
        ('items[2]',)
        """
        parts: list[str] = []
        for kind, position, _ in stack:
            if kind == "[":
                parts[-1:] = [f"{parts[-1] if parts else ''}[{position}]"]
            elif position != "":
                parts.append(position)
        return tuple(parts)

    # Private because grouping is a presentation choice of search().
    @staticmethod
    def _group(path: tuple[str, ...]) -> tuple[str, ...]:
        """Return the path of the deepest stable ID in a line's path, or its section.

        Args:
            path: A line's JSON path.

        Returns:
            The path up to and including the deepest ID, or the first two
            parts when the path holds no ID.

        Raises:
            Nothing.
        """
        for depth in range(len(path), 0, -1):
            if STABLE_ID.match(path[depth - 1]):
                return path[:depth]
        return path[:2]

    # Private because it only assembles the groups search() collects.
    @staticmethod
    def _match(
        group: tuple[str, ...], occurrences: list[OccurrenceRecord], terms: tuple[str, ...]
    ) -> RuleMatchRecord:
        """Return one group's match record.

        Args:
            group: The group's JSON path.
            occurrences: The group's matching lines.
            terms: The search terms, which set the order of the hit terms.

        Returns:
            The group's stable ID, path, hit terms, and occurrences.

        Raises:
            Nothing.
        """
        hit = {term for occurrence in occurrences for term in occurrence.terms}
        last = group[-1] if group else ""
        return RuleMatchRecord(
            stable_id=last if STABLE_ID.match(last) else "",
            json_path=".".join(group),
            terms=tuple(term for term in terms if term in hit),
            occurrences=tuple(occurrences),
        )


class MarketplaceSearch:
    """Find search terms in the installed FedRAMP Marketplace offerings."""

    @staticmethod
    def search(terms: tuple[str, ...]) -> SectionRecord:
        """Return every offering whose listing holds a term, with its certification status.

        Searched fields: business categories, service and provider names,
        service acronym, service type, and certification type. Offerings that
        hit more terms come first.

        Args:
            terms: The search terms.

        Returns:
            The number of matching offerings and the offerings.

        Raises:
            InstallationError: If the product file or change log cannot be read.
        """
        products = InstalledData.read_json(MARKETPLACE_DIR / PRODUCTS_FILE).get("data", {})
        changelog = InstalledData.read_json(MARKETPLACE_DIR / CHANGELOG_FILE).get("data", {})
        packages = [p for p in products.get("frc-cso-pkg", []) if isinstance(p, dict)]
        history = MarketplaceSearch._status_history(changelog.get("certprocessstatuschangelog", []))
        fields = [MarketplaceSearch._fields(package) for package in packages]
        corpus = " ".join(
            text for listing in fields for values in listing.values() for text in values
        )
        matcher = TermMatcher(terms, corpus)
        matches = []
        for index, (package, listing) in enumerate(zip(packages, fields, strict=True)):
            hits = {name: matcher.hits(" | ".join(values)) for name, values in listing.items()}
            hit_terms = {term for found in hits.values() for term in found}
            if hit_terms:
                matches.append(MarketplaceSearch._offering(
                    index, package, listing, history,
                    tuple(term for term in terms if term in hit_terms),
                    tuple(name for name, found in hits.items() if found),
                ))
        matches.sort(key=lambda offering: len(offering.terms), reverse=True)
        return SectionRecord(count=len(matches), matches=tuple(matches))

    # Private because the field list is the search scope search() documents.
    @staticmethod
    def _fields(package: dict) -> dict[str, tuple[str, ...]]:
        """Return the searchable fields of one product listing.

        Args:
            package: One entry of the FRC-CSO-PKG product file.

        Returns:
            Each searched field mapped to its text values.

        Raises:
            Nothing: missing fields become empty tuples.
        """
        identification = package.get("serviceIdentification", {})
        properties = package.get("serviceProperties", {})
        return {
            "business_category": MarketplaceSearch._texts(properties.get("businessCategory", [])),
            "service_name": MarketplaceSearch._texts(identification.get("serviceName", "")),
            "provider_name": MarketplaceSearch._texts(identification.get("providerName", "")),
            "service_acronym": MarketplaceSearch._texts(identification.get("serviceAcronym", "")),
            "service_type": MarketplaceSearch._texts(properties.get("serviceType", [])),
            "certification_type": MarketplaceSearch._texts(
                identification.get("certificationType", "")
            ),
        }

    # Private because only _fields() and _offering() read provider-supplied values.
    @staticmethod
    def _texts(value: object) -> tuple[str, ...]:
        """Return a provider-supplied value as a tuple of non-empty strings.

        Args:
            value: A string, a list of strings, or anything else.

        Returns:
            The string values; empty for anything that holds no text.

        Raises:
            Nothing.
        """
        values = value if isinstance(value, list) else [value]
        return tuple(
            str(item) for item in values if isinstance(item, (str, int, float)) and str(item)
        )

    # Private because the change log layout is an internal detail of search().
    @staticmethod
    def _status_history(rows: list) -> dict[str, tuple[StatusChangeRecord, ...]]:
        """Return each product's status changes, oldest first.

        Args:
            rows: The certprocessstatuschangelog entries.

        Returns:
            Each product ID mapped to its changes, sorted by transition date,
            then recorded date.

        Raises:
            Nothing: rows that are not objects are skipped.
        """
        history: dict[str, list[StatusChangeRecord]] = {}
        for row in rows:
            if isinstance(row, dict):
                history.setdefault(str(row.get("product_id", "")), []).append(StatusChangeRecord(
                    from_status=str(row.get("from_status") or ""),
                    to_status=str(row.get("to_status") or ""),
                    transition_date=str(row.get("transition_date") or ""),
                    recorded_date=str(row.get("recorded_date") or ""),
                    cert_type=str(row.get("cert_type") or ""),
                    cert_path=str(row.get("cert_path") or ""),
                    cert_class=str(row.get("cert_class") or ""),
                ))
        return {
            product: tuple(sorted(changes, key=lambda c: (c.transition_date, c.recorded_date)))
            for product, changes in history.items()
        }

    # Private because it only assembles the matches search() finds.
    @staticmethod
    def _offering(
        index: int,
        package: dict,
        listing: dict[str, tuple[str, ...]],
        history: dict[str, tuple[StatusChangeRecord, ...]],
        terms: tuple[str, ...],
        fields: tuple[str, ...],
    ) -> OfferingRecord:
        """Return one matching offering with its published status and history.

        Args:
            index: The offering's position in the product file.
            package: The offering's product entry.
            listing: The offering's searchable fields from _fields().
            history: Every product's status changes.
            terms: The terms the offering hit.
            fields: The fields the terms hit.

        Returns:
            The offering record.

        Raises:
            Nothing.
        """
        package_id = str(package.get("serviceIdentification", {}).get("fedRampPackageId", ""))
        changes = history.get(package_id, ())
        unlisted = StatusChangeRecord(NO_PUBLISHED_STATUS, NO_PUBLISHED_STATUS, "", "", "", "", "")
        latest = changes[-1] if changes else unlisted
        services = package.get("certifiedServices", [])
        return OfferingRecord(
            entry_index=index,
            package_id=package_id,
            provider_name=" ".join(listing["provider_name"]),
            service_name=" ".join(listing["service_name"]),
            certification_type=" ".join(listing["certification_type"]),
            business_categories=listing["business_category"],
            certification_status=latest.to_status,
            status_date=latest.transition_date,
            certification_path=latest.cert_path,
            certification_class=latest.cert_class,
            certified_services=tuple(
                name
                for service in (services if isinstance(services, list) else [])
                for name in MarketplaceSearch._texts(
                    service.get("serviceName", "") if isinstance(service, dict) else service
                )
            ),
            status_changes=changes,
            terms=terms,
            fields=fields,
        )


class CommandLine:
    """Convert command-line arguments into a CommandRecord."""

    @staticmethod
    def parse(argv: list[str]) -> CommandRecord:
        """Return the command line as typed values.

        Search terms may be separated by spaces, commas, or both.

        Args:
            argv: The arguments after the program name.

        Returns:
            The action, search terms, release name, and document name.

        Raises:
            SystemExit: With status 2 when the arguments are invalid or hold
                no search term; argparse writes the usage to standard error.
        """
        parser = argparse.ArgumentParser(
            description="Install and search the FedRAMP Consolidated Rules and Marketplace.",
            formatter_class=argparse.RawDescriptionHelpFormatter,
            epilog=(
                "exit codes:\n"
                f"  {EXIT_OK}  ok\n"
                f"  {EXIT_USAGE}  invalid arguments, or no search term\n"
                f"  {EXIT_REJECTED}  rejected: FedRAMP published no release with that name\n"
                f"  {EXIT_FAILED}  failed: download, archive, or installed data error\n"
                f"  {EXIT_MISSING_DEPENDENCY}  jsonschema is not installed\n"
                f"  {EXIT_INVALID}  invalid: the rules fail their schema\n"
                "\nexamples:\n"
                '  fedramp_cli.py search "AI" "Artificial Intelligence" "20x"\n'
                "  fedramp_cli.py update\n"
                "  fedramp_cli.py update --release 2026.11.02.01\n"
                "  fedramp_cli.py show rules"
            ),
        )
        actions = parser.add_subparsers(dest="action", required=True)
        search = actions.add_parser("search", help="search the rules and the Marketplace")
        search.add_argument("terms", nargs="+", help="plain-text terms; any term may match")
        update = actions.add_parser(
            "update", help="install a rules release and the Marketplace data"
        )
        update.add_argument("--release", default="", help="release name; default: the newest")
        show = actions.add_parser("show", help="print an installed document as JSON")
        show.add_argument("document", choices=sorted(DOCUMENTS))
        arguments = parser.parse_args(argv)
        terms = tuple(dict.fromkeys(
            part.strip()
            for term in getattr(arguments, "terms", [])
            for part in term.split(",")
            if part.strip()
        ))
        if arguments.action == "search" and not terms:
            parser.error("search needs at least one term")
        return CommandRecord(
            action=arguments.action,
            terms=terms,
            release=getattr(arguments, "release", ""),
            document=getattr(arguments, "document", ""),
        )


def main() -> int:
    """Run the command, print its result, and return the exit status.

    update, and the first search or show, install the rules and the
    Marketplace data. Every run validates the rules against their schema.
    search and update print one JSON report; show prints the document.
    A failure prints a JSON report and also writes its reason to standard error.

    Returns:
        0 on success, 4 for an unknown release, 5 for a download, archive,
        or installed data failure, 7 when the rules fail their schema.

    Raises:
        SystemExit: With status 2 when the arguments are invalid.
    """
    command = CommandLine.parse(sys.argv[1:])
    report: dict = {"status": "ok", "command": command.action}
    exit_status = EXIT_OK
    try:
        if command.action == "update" or not InstalledData.present():
            name, rules_root = RulesInstaller.stage(command.release)
            SchemaValidator.validate(rules_root / RULES_FILE, rules_root / SCHEMA_FILE)
            commit, marketplace_root = MarketplaceInstaller.stage()
            RulesInstaller.install(name, rules_root)
            MarketplaceInstaller.install(commit, marketplace_root)
        release = InstalledData.release()
        snapshot = InstalledData.snapshot()
        report.update(release=asdict(release), snapshot=asdict(snapshot))
        SchemaValidator.validate(RULES_DIR / RULES_FILE, RULES_DIR / SCHEMA_FILE)
        if command.action == "show":
            # Printed here and returned early: show's output is the document itself, not a report.
            print(DOCUMENTS[command.document].read_text(encoding="utf-8"), end="")
            return EXIT_OK
        if command.action == "search":
            report.update(terms=list(command.terms))
            report.update(rules=asdict(RulesSearch.search(command.terms)))
            report.update(marketplace=asdict(MarketplaceSearch.search(command.terms)))
    except UnknownReleaseError as error:
        report.update(status="rejected", error=str(error))
        exit_status = EXIT_REJECTED
    except SchemaError as error:
        report.update(status="invalid", error=str(error))
        exit_status = EXIT_INVALID
    except (DownloadError, ArchiveError, InstallationError, OSError) as error:
        report.update(status="failed", error=str(error))
        exit_status = EXIT_FAILED
    if exit_status != EXIT_OK:
        print(report["error"], file=sys.stderr)
    print(json.dumps(report, indent=2))
    return exit_status


if __name__ == "__main__":
    sys.exit(main())
