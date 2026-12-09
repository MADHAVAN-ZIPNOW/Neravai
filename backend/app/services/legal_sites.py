"""The only websites the project chat may search or open: Indian courts, statutes, gazettes, Tamil Nadu government services and legal news.

Set PROJECT_AGENT_WEB_SITES (comma-separated domains) to replace the list. A subdomain of a listed domain is allowed too.
Review this list with the lawyers who use the app: every site here can be read by Claude, and nothing else can be.
"""
import os
from typing import Tuple
from urllib.parse import urlsplit

DEFAULT_SITES = (
    "indiankanoon.org",        # judgments and statutes search
    "sci.gov.in",              # Supreme Court of India
    "main.sci.gov.in",
    "mhc.tn.gov.in",           # Madras High Court
    "ecourts.gov.in",          # eCourts (case status, orders)
    "services.ecourts.gov.in",
    "indiacode.nic.in",        # India Code: central acts
    "legislative.gov.in",      # Legislative Department
    "lawmin.gov.in",           # Ministry of Law and Justice
    "egazette.gov.in",         # Gazette of India
    "eservices.tn.gov.in",     # Tamil Nadu e-services (patta, chitta, etc.)
    "tnreginet.gov.in",        # Tamil Nadu registration department
    "livelaw.in",              # legal news
    "barandbench.com",
)


def allowed_sites() -> Tuple[str, ...]:
    configured = [s.strip().lower() for s in (os.environ.get("PROJECT_AGENT_WEB_SITES") or "").split(",") if s.strip()]
    return tuple(configured) or DEFAULT_SITES


def url_allowed(url: str, sites: Tuple[str, ...] = ()) -> bool:
    """True for an https address on a listed site (or a subdomain of one). Anything else, or an address that cannot be read, is refused."""
    try:
        parts = urlsplit(url.strip())
        host = (parts.hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    if parts.scheme != "https" or not host or parts.username or parts.password:
        return False
    return any(host == site or host.endswith("." + site) for site in (sites or allowed_sites()))
