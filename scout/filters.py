"""Hard filters: role, seniority, age and eligibility from India."""
from __future__ import annotations

import re

from .models import Job


def _has(text: str, words: list[str]) -> list[str]:
    """Return the words that appear in text as whole words/phrases."""
    found = []
    for w in words:
        if re.search(r"(?<![a-z0-9])" + re.escape(w.lower()) + r"(?![a-z0-9])", text):
            found.append(w)
    return found


def role_ok(job: Job, s: dict) -> tuple[bool, bool]:
    """Return (keep, is_senior)."""
    title = job.title.lower()
    if not _has(title, s["title_must_match"]):
        return False, False
    if _has(title, s["title_exclude"]):
        return False, False
    senior = bool(_has(title, s["seniority_words"]))
    if not senior and not s.get("allow_plain_pm", True):
        return False, False
    return True, senior


def fresh_enough(job: Job, s: dict) -> bool:
    age = job.age_days
    return age is None or age <= s["max_age_days"]


def eligibility(job: Job, s: dict) -> tuple[str, str]:
    """Label a job Open to India / Visa sponsorship / Unclear / Not eligible, with a reason."""
    location = job.location.lower()
    text = job.text_blob()

    blocked = _has(text, s["not_eligible_words"])
    loc_india = _has(location, s["india_ok_words"])
    text_india = _has(text, ["india", "apac"])
    sponsor = _has(text, s["sponsor_words"])
    target = _has(location, s["target_countries"])
    is_remote = bool(job.remote_flag) or "remote" in location or "anywhere" in location
    bangalore = _has(location, ["bangalore", "bengaluru"])

    if blocked and not (loc_india or text_india or sponsor):
        return "Not eligible", f'says "{blocked[0]}"'
    if loc_india:
        wide = _has(location, ["anywhere", "worldwide", "work from anywhere", "global remote", "apac", "asia"])
        if is_remote or wide:
            return "Open to India", f'remote, location "{job.location}"'
        if bangalore:
            return "Bangalore hybrid/office", f'based in {bangalore[0].title()}, not fully remote'
        return "Not eligible", f'office in India outside Bangalore ("{job.location}")'
    if text_india and (is_remote or not location.strip()):
        return "Open to India", f'remote, description mentions "{text_india[0]}"'
    if sponsor:
        return "Visa sponsorship", f'mentions "{sponsor[0]}"'
    if target:
        return "Unclear", f"based in {target[0].title()}, no sponsorship mentioned - ask the recruiter"
    if (job.remote_flag or "remote" in location) and not location.replace("remote", "").strip(" ,-()/"):
        return "Unclear", "remote, no location limits stated"
    if not location.strip():
        return "Unclear", "location not stated - check the posting"
    return "Not eligible", f'location "{job.location}" not open to India'
