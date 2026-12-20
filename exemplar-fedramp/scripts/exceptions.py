"""Failures reported by FedRAMP installation, validation, and search."""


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

        Returns:
            Nothing.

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


class MissingDependencyError(Exception):
    """Raised when the JSON Schema validator cannot be loaded."""
