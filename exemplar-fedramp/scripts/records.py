"""Immutable command, release, snapshot, and search result records."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class JsonDocumentRecord:
    """An original JSON document and its parsed object."""

    text: str
    data: dict


@dataclass(frozen=True)
class MarketplaceExportRecord:
    """A validated product or change log export with its original text."""

    text: str
    exported: str
    rows: tuple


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
