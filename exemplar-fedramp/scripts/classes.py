"""Install, validate, and search FedRAMP rules and Marketplace data."""

from __future__ import annotations

import difflib
import json
import re
import shutil
import urllib.error
import urllib.request
import zipfile
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from exceptions import (
    ArchiveError, DownloadError, InstallationError, MissingDependencyError,
    SchemaError, UnknownReleaseError,
)
from records import (
    JsonDocumentRecord, MarketplaceExportRecord, OccurrenceRecord, OfferingRecord,
    ReleaseRecord, RuleMatchRecord, SectionRecord, SnapshotRecord, StatusChangeRecord,
)

SKILL_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = SKILL_ROOT / "data" / "fedramp"
BACKUP_DIR = DATA_DIR.with_name(".fedramp-previous")
RULES_DIR = DATA_DIR / "rules"
MARKETPLACE_DIR = DATA_DIR / "marketplace"
GENERATED_RULES_DIR = SKILL_ROOT / "generated" / "fedramp" / "rules"
GENERATED_MARKETPLACE_DIR = SKILL_ROOT / "generated" / "fedramp" / "marketplace"

RULES_FILE = "fedramp-consolidated-rules.json"
SCHEMA_FILE = "fedramp-consolidated-rules.schema.json"
PRODUCTS_FILE = "fedramp-frc-cso-pkg.json"
CHANGELOG_FILE = "fedramp-status-changelog.json"
COLLECTIONS = {PRODUCTS_FILE: "frc-cso-pkg", CHANGELOG_FILE: "certprocessstatuschangelog"}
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


class Installation:
    """Prepare both datasets before replacing the installed pair."""

    @staticmethod
    def write(target: Path, copies: dict[str, Path], record_name: str, record: dict) -> None:
        """Copy one dataset and its metadata into a fresh staging directory.

        Args:
            target: The staged dataset directory.
            copies: Destination names mapped to unpacked files.
            record_name: The metadata file name.
            record: Metadata to serialize.

        Returns:
            Nothing.

        Raises:
            InstallationError: If a file cannot be copied or written.
        """
        try:
            for relative, source in copies.items():
                destination = target / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, destination)
            (target / record_name).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        except OSError as error:
            raise InstallationError(f"Cannot prepare {target}: {error}") from error

    @staticmethod
    def replace(name: str, rules: Path, commit: str, marketplace: Path) -> None:
        """Publish both staged datasets together and undo a failed rename.

        Args:
            name: The rules release name.
            rules: The unpacked rules directory.
            commit: The Marketplace snapshot commit.
            marketplace: The unpacked Marketplace directory.

        Returns:
            Nothing.

        Raises:
            InstallationError: If staging or publishing the pair fails.
        """
        if BACKUP_DIR.exists():
            raise InstallationError(f"Recover the installation at {BACKUP_DIR} before updating")
        try:
            DATA_DIR.parent.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=DATA_DIR.parent, prefix=".fedramp-") as temp:
                staged = Path(temp) / "fedramp"
                RulesInstaller.install(name, rules, staged / RULES_DIR.name)
                MarketplaceInstaller.install(commit, marketplace, staged / MARKETPLACE_DIR.name)
                if DATA_DIR.exists():
                    DATA_DIR.rename(BACKUP_DIR)
                try:
                    staged.rename(DATA_DIR)
                except OSError:
                    if BACKUP_DIR.exists():
                        BACKUP_DIR.rename(DATA_DIR)
                    raise
        except OSError as error:
            raise InstallationError(f"Cannot publish {DATA_DIR}: {error}") from error
        shutil.rmtree(BACKUP_DIR, ignore_errors=True)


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
    def install(name: str, root: Path, target: Path) -> ReleaseRecord:
        """Stage the formatted JSON and the release record.

        Every formatted JSON file is copied with its folder, such as 20x/ and
        rev5/; every minified copy is discarded.

        Args:
            name: The release name.
            root: The unpacked release directory from stage().
            target: The staging directory for the rules.

        Returns:
            The staged release.

        Raises:
            InstallationError: If the rules cannot be read or the copy fails.
        """
        copies = {
            path.relative_to(root).as_posix(): path
            for path in sorted(root.rglob("*.json"))
            if not path.name.endswith(MINIFIED_SUFFIX)
        }
        info = InstalledData.read_json(root / RULES_FILE).data.get("info", {})
        record = ReleaseRecord(
            name=name,
            baseline=str(info.get("meta", {}).get("baseline", "")),
            version=str(info.get("version", "")),
            last_updated=str(info.get("last_updated", "")),
            source_url=RULES_RELEASE_URL.format(name=name),
            files=tuple(copies),
        )
        Installation.write(target, copies, RELEASE_RECORD_FILE, asdict(record))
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
    def install(commit: str, root: Path, target: Path) -> SnapshotRecord:
        """Stage the product file, change log, and snapshot record.

        Args:
            commit: The snapshot's commit ID from stage().
            root: The unpacked snapshot directory from stage().
            target: The staging directory for the Marketplace.

        Returns:
            The staged snapshot.

        Raises:
            InstallationError: If a file cannot be read or the copy fails.
        """
        copies = {name: root / name for name in COLLECTIONS}
        validator = SchemaValidator()
        record = SnapshotRecord(
            source_url=MARKETPLACE_URL,
            commit=commit,
            products_exported=validator.marketplace(copies[PRODUCTS_FILE]).exported,
            changelog_exported=validator.marketplace(copies[CHANGELOG_FILE]).exported,
            files=tuple(copies),
        )
        Installation.write(target, copies, SNAPSHOT_RECORD_FILE, asdict(record))
        return record


class InstalledData:
    """Read what update installed under data/fedramp."""

    @staticmethod
    def present() -> bool:
        """Distinguish a new installation from an incomplete one.

        Args:
            None.

        Returns:
            True when the rules release and the Marketplace snapshot are installed.

        Raises:
            InstallationError: If either record is missing from a populated directory.
            OSError: If the installation directory cannot be read.
        """
        if not DATA_DIR.exists() or not any(DATA_DIR.iterdir()):
            if BACKUP_DIR.exists():
                raise InstallationError("An update is incomplete. Check the backup before retrying.")
            return False
        for path in (RULES_DIR / RELEASE_RECORD_FILE, MARKETPLACE_DIR / SNAPSHOT_RECORD_FILE):
            if not path.is_file():
                raise InstallationError(f"Missing {path.name}. Run update --release NAME.")
        return True

    @staticmethod
    def release() -> ReleaseRecord:
        """Return the installed rules release.

        Args:
            None.

        Returns:
            The release record update wrote.

        Raises:
            InstallationError: If the record is missing or malformed.
        """
        data = InstalledData.read_json(RULES_DIR / RELEASE_RECORD_FILE).data
        try:
            return ReleaseRecord(**{**data, "files": tuple(data["files"])})
        except (KeyError, TypeError) as error:
            raise InstallationError(f"Malformed {RELEASE_RECORD_FILE}; run update") from error

    @staticmethod
    def snapshot() -> SnapshotRecord:
        """Return the installed Marketplace snapshot.

        Args:
            None.

        Returns:
            The snapshot record update wrote.

        Raises:
            InstallationError: If the record is missing or malformed.
        """
        data = InstalledData.read_json(MARKETPLACE_DIR / SNAPSHOT_RECORD_FILE).data
        try:
            return SnapshotRecord(**{**data, "files": tuple(data["files"])})
        except (KeyError, TypeError) as error:
            raise InstallationError(f"Malformed {SNAPSHOT_RECORD_FILE}; run update") from error

    @staticmethod
    def read_json(path: Path) -> JsonDocumentRecord:
        """Parse a JSON file that holds an object.

        Args:
            path: The file to read.

        Returns:
            The original text and the object parsed from it.

        Raises:
            InstallationError: If the file is missing, unreadable, or not a
                JSON object. The original error is chained as the cause.
        """
        try:
            text = path.read_text(encoding="utf-8")
            data = json.loads(text)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
            raise InstallationError(f"Cannot read {path}: {error}") from error
        if not isinstance(data, dict):
            raise InstallationError(f"{path} does not hold a JSON object")
        return JsonDocumentRecord(text, data)


class SchemaValidator:
    """Validate rules and Marketplace exports with JSON Schema Draft 2020-12."""

    def __init__(self) -> None:
        """Load the validator before attempting a download.

        Args:
            None.

        Returns:
            Nothing.

        Raises:
            MissingDependencyError: If jsonschema cannot supply the validator.
        """
        try:
            from jsonschema import Draft202012Validator, exceptions
            from referencing.exceptions import Unresolvable
        except ImportError as error:
            raise MissingDependencyError(
                f"Cannot load jsonschema ({error}). Run python -m pip install 'jsonschema>=4.18' "
                "in the skill's virtual environment."
            ) from error
        self._validator = Draft202012Validator
        self._schema_errors = (exceptions.SchemaError, exceptions.UnknownType, Unresolvable)

    def validate(self, rules_path: Path, schema_path: Path) -> str:
        """Check the release schema before validating its consolidated rules.

        Args:
            rules_path: The consolidated rules file.
            schema_path: The schema shipped in the same release.

        Returns:
            The text of the validated rules.

        Raises:
            SchemaError: If the rules violate the schema.
            InstallationError: If either file is unreadable or the schema is malformed.
        """
        rules = InstalledData.read_json(rules_path)
        schema = InstalledData.read_json(schema_path).data
        try:
            self._validator.check_schema(schema)
            errors = sorted(
                self._validator(schema).iter_errors(rules.data),
                key=lambda error: [str(part) for part in error.path],
            )
        except self._schema_errors as error:
            raise InstallationError(f"Invalid {schema_path.name}. {error}") from error
        if errors:
            shown = "; ".join(
                f"{'.'.join(str(part) for part in error.path) or '(root)'}: {error.message}"
                for error in errors[:SCHEMA_ERRORS_SHOWN]
            )
            noun = "violation" if len(errors) == 1 else "violations"
            raise SchemaError(f"{rules_path.name} has {len(errors)} schema {noun}: {shown}")
        return rules.text

    def marketplace(self, path: Path) -> MarketplaceExportRecord:
        """Check that a Marketplace export includes its required list.

        Args:
            path: The product or change log file.

        Returns:
            The original document, export timestamp and collection.

        Raises:
            InstallationError: If the export is unreadable or malformed.
        """
        document = InstalledData.read_json(path)
        key = COLLECTIONS[path.name]
        data_schema = {
            "type": "object", "required": [key], "properties": {key: {"type": "array"}}
        }
        if not self._validator(data_schema).is_valid(document.data.get("data")):
            raise InstallationError(f"{path.name} must contain an array at data.{key}")
        metadata = document.data.get("metadata", {})
        if not isinstance(metadata, dict):
            raise InstallationError(f"{path.name} metadata must be an object")
        return MarketplaceExportRecord(
            document.text,
            str(metadata.get("export_timestamp", "")),
            tuple(document.data["data"][key]),
        )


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

        Returns:
            Nothing.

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
    def search(terms: tuple[str, ...], text: str) -> SectionRecord:
        """Return every line that holds a term, grouped by the ID that contains it.

        Keep line numbers, JSON paths and stable IDs for citations.
        Groups that hit more terms come first.

        Args:
            terms: The search terms.
            text: The validated rules from this command's installation.

        Returns:
            The total number of matching lines and the matches.

        Raises:
            Nothing.
        """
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
    def search(
        terms: tuple[str, ...], products: MarketplaceExportRecord,
        changelog: MarketplaceExportRecord,
    ) -> SectionRecord:
        """Return every offering whose listing holds a term, with its certification status.

        Searched fields: business categories, service and provider names,
        service acronym, service type, and certification type. Offerings that
        hit more terms come first.

        Args:
            terms: The search terms.
            products: The validated product export for the snapshot.
            changelog: The validated status changes for the same snapshot.

        Returns:
            The number of matching offerings and the offerings.

        Raises:
            Nothing.
        """
        packages = [p for p in products.rows if isinstance(p, dict)]
        history = MarketplaceSearch._status_history(changelog.rows)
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
    def _status_history(rows: tuple) -> dict[str, tuple[StatusChangeRecord, ...]]:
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
