"""Data model for one job posting."""
from __future__ import annotations

import hashlib
import html
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")


def clean_text(raw: Optional[str]) -> str:
    """Turn HTML (sometimes escaped twice) into plain, single-spaced text."""
    if not raw:
        return ""
    text = html.unescape(html.unescape(raw))
    text = _TAG.sub(" ", text)
    return _SPACE.sub(" ", text).strip()


@dataclass
class Job:
    title: str
    company: str
    source: str                      # e.g. "Greenhouse", "Remotive"
    url: str                         # link to the original posting
    location: str = ""
    description: str = ""
    posted: Optional[datetime] = None
    apply_url: str = ""
    company_website: str = ""
    company_size: str = "size unknown"
    salary: str = ""
    remote_flag: Optional[bool] = None  # True when the source marks it remote
    verified_region: bool = False       # True when the source itself confirms India is allowed
    funding_note: str = ""              # funding headline, for recently funded companies

    # Filled in by filters and scoring
    eligibility: str = ""            # Open to India / Visa sponsorship / Unclear / Not eligible
    eligibility_reason: str = ""
    score: int = 0                   # 0-10
    fit_reason: str = ""
    gaps: str = ""
    key_requirements: list[str] = field(default_factory=list)
    status: str = "New"

    @property
    def job_id(self) -> str:
        key = f"{self.source}|{self.company}|{self.title}|{self.url}".lower()
        return hashlib.sha1(key.encode()).hexdigest()[:12]

    @property
    def age_days(self) -> Optional[float]:
        if not self.posted:
            return None
        posted = self.posted if self.posted.tzinfo else self.posted.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - posted).total_seconds() / 86400

    def text_blob(self) -> str:
        return f"{self.title} {self.location} {self.description}".lower()
