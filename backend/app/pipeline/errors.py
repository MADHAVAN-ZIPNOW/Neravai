class PermanentError(Exception):
    """The file can never be processed (corrupt, unsupported). Never retried."""

    def __init__(self, message: str, destination: str = "quarantine"):
        super().__init__(message)
        self.destination = destination


class EarlyFinish(Exception):
    """The job is complete before the last stage (duplicate, zip unpacked, excluded folder)."""

    def __init__(self, status: str, message: str, destination: str):
        super().__init__(message)
        self.status = status
        self.destination = destination


class RetryableError(Exception):
    """Unexpected or transient failure; the worker retries with backoff."""
