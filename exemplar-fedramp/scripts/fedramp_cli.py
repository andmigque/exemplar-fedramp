"""Install and search the FedRAMP Consolidated Rules and the FedRAMP Marketplace.

The script installs a published rules release and a Marketplace data snapshot
under data/fedramp, validates the rules against their schema, and searches
both with plain-text terms. Every run prints one JSON object to standard
output, except `show`, which prints the requested document itself.

    python scripts/fedramp_cli.py search "AI" "Artificial Intelligence" "20x"
    python scripts/fedramp_cli.py update --release 2026.11.02.01
    python scripts/fedramp_cli.py show rules
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict

from classes import (
    CHANGELOG_FILE, DATA_DIR, DOCUMENTS, MARKETPLACE_DIR, RULES_DIR, RULES_FILE, SCHEMA_FILE,
    Installation, InstalledData, MarketplaceInstaller, MarketplaceSearch,
    RulesInstaller, RulesSearch, SchemaValidator, TermMatcher,
)
from exceptions import (
    ArchiveError, DownloadError, InstallationError, MissingDependencyError,
    SchemaError, UnknownReleaseError,
)
from records import CommandRecord

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_REJECTED = 4
EXIT_FAILED = 5
EXIT_MISSING_DEPENDENCY = 6
EXIT_INVALID = 7


class CommandLine:
    """Convert command-line arguments into a CommandRecord."""

    @staticmethod
    def parse(argv: list[str]) -> CommandRecord:
        """Return the command line as typed values.

        Search terms may be separated by spaces, commas, or both. Ignore
        terms with no words after normalization.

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
            if TermMatcher.normalize(part).strip()
        ))
        if arguments.action == "search" and not terms:
            parser.error("search needs at least one term containing a letter or number")
        return CommandRecord(
            action=arguments.action,
            terms=terms,
            release=getattr(arguments, "release", ""),
            document=getattr(arguments, "document", ""),
        )


def main() -> int:
    """Run the command, print its result, and return the exit status.

    Updates and the first search install the rules and the
    Marketplace data. Every run validates the rules against their schema.
    search and update print one JSON report; show prints the document.
    A failure prints a JSON report and also writes its reason to standard error.

    Args:
        None.

    Returns:
        0 on success, 4 for an unknown release, 5 for a download, archive,
        or installed data failure, 6 when jsonschema is unavailable, and 7
        when the rules fail their schema.

    Raises:
        SystemExit: With status 2 when the arguments are invalid.
    """
    command = CommandLine.parse(sys.argv[1:])
    report: dict = {"status": "ok", "command": command.action}
    exit_status = EXIT_OK
    try:
        validator = SchemaValidator()
        if command.action == "show" and not InstalledData.present():
            raise InstallationError("No installation found. Run update before show.")
        if command.action == "update" or (
            command.action == "search" and not InstalledData.present()
        ):
            name, rules_root = RulesInstaller.stage(command.release)
            validator.validate(rules_root / RULES_FILE, rules_root / SCHEMA_FILE)
            commit, marketplace_root = MarketplaceInstaller.stage()
            Installation.replace(name, rules_root, commit, marketplace_root)
        # Publication renames the complete directory. Pin every input before searching.
        installed = DATA_DIR.stat()
        release = InstalledData.release()
        snapshot = InstalledData.snapshot()
        report.update(release=asdict(release), snapshot=asdict(snapshot))
        rules_text = validator.validate(RULES_DIR / RULES_FILE, RULES_DIR / SCHEMA_FILE)
        exports = {}
        if command.action == "search" or command.document == "marketplace":
            exports["products"] = validator.marketplace(DOCUMENTS["marketplace"])
        if command.action == "search":
            exports["changes"] = validator.marketplace(MARKETPLACE_DIR / CHANGELOG_FILE)
        current = DATA_DIR.stat()
        if not os.path.samestat(installed, current) or installed.st_ctime_ns != current.st_ctime_ns:
            report = {"command": command.action}
            raise InstallationError("The installation changed while reading. Retry the command.")
        if command.action == "show":
            document = exports["products"].text if command.document == "marketplace" else rules_text
            print(document, end="")
            return EXIT_OK
        if command.action == "search":
            rules = RulesSearch.search(command.terms, rules_text)
            marketplace = MarketplaceSearch.search(
                command.terms, exports["products"], exports["changes"]
            )
            report.update(terms=list(command.terms))
            report.update(rules=asdict(rules), marketplace=asdict(marketplace))
    except MissingDependencyError as error:
        report = {"status": "failed", "error": str(error)}
        exit_status = EXIT_MISSING_DEPENDENCY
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
