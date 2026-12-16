"""Free keyword scoring (0-10) against the profile in settings.yaml."""
from __future__ import annotations

import re

from .filters import _has
from .models import Job

_REQ_LINE = re.compile(r"(\d+\+?\s*(?:years|yrs)[^.;]{0,80})", re.I)


def score(job: Job, s: dict, senior: bool) -> None:
    text = job.text_blob()
    strong = _has(text, s["strong_keywords"])
    good = _has(text, s["good_keywords"])
    gaps = _has(text, s["gap_keywords"])

    points = 2.0                                  # passed every hard filter
    points += min(len(strong), 5) * 1.0
    points += min(len(good) * 0.5, 3.0)
    points += 1.0 if senior else -1.0
    if job.eligibility in ("Open to India", "Visa sponsorship"):
        points += 1.0          # remote or relocation: first preference
    # "Bangalore hybrid/office" gets no bonus, so remote roles rank above it
    points -= len(gaps)
    if job.funding_note:
        points += 1.0          # recently funded companies are hiring and growing

    job.score = max(0, min(10, round(points)))
    matched = strong[:4] + [g for g in good if g not in strong][:3]
    job.fit_reason = "Matches: " + ", ".join(matched) if matched else "Few keyword matches"
    if job.funding_note:
        job.fit_reason = f"Recently funded ({job.funding_note}). " + job.fit_reason
    job.gaps = ", ".join(gaps) if gaps else ""
    job.key_requirements = [m.strip() for m in _REQ_LINE.findall(job.description)][:3]
