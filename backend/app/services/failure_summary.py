from typing import Optional

# (text to look for in the error message, plain-language reason, can a retry help?)
RULES = (
    ("unsupported or unsafe file type", "Not a readable document", False),
    ("duplicate file", "Same content was already ingested", False),
    ("password", "File is password-protected", False),
    ("encrypted", "File is encrypted", False),
    ("corrupt", "File is damaged or corrupt", False),
    ("too large", "File is larger than the allowed size", False),
    ("timed out", "A service took too long to answer", True),
    ("timeout", "A service took too long to answer", True),
    ("connection", "A service was not reachable", True),
    ("amqp", "The job queue was not reachable", True),
    ("memory", "The worker ran out of memory", True),
)
ADVICE_NO_RETRY = "Retrying will not change this. Fix or remove the file."
ADVICE_RETRY = "This looks temporary. Retry should work."
ADVICE_UNKNOWN = "Cause not recognised. Open Details for the stage log, then retry."


def summarize_failure(error_message: Optional[str], stage: Optional[str]) -> dict:
    """Short why-it-failed text for the dashboard, and whether the Retry button can help."""
    message = (error_message or "").strip()
    lowered = message.lower()
    for needle, reason, retryable in RULES:
        if needle in lowered:
            detail = message.rsplit(":", 1)[-1].strip() if needle.startswith("unsupported") else ""
            text = f"{reason} ({detail})" if detail else reason
            return {"reason": text, "retryable": retryable, "advice": ADVICE_RETRY if retryable else ADVICE_NO_RETRY}
    reason = f"Failed at {stage or 'an unknown stage'}" + (f": {message[:140]}" if message else "")
    return {"reason": reason, "retryable": True, "advice": ADVICE_UNKNOWN}
