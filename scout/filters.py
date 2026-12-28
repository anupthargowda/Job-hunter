"""Hard filters: role, seniority, age and eligibility from India.

Eligibility is strict: a job only counts as open to you when the posting (or the job site's
own data) says so. Anything uncertain is saved as "Check" and never sent as a shortlist.
"""
from __future__ import annotations

import re

from .models import Job

STRONG = ("Open to India", "Visa sponsorship", "Bangalore hybrid/office")

# Words that show an ad is written in another language (it will almost always need that language).
_FOREIGN = {
    "Swedish": ["och", "att", "för", "med", "som", "vi", "du", "erfarenhet", "arbeta", "tjänsten"],
    "German": ["und", "der", "die", "das", "wir", "mit", "für", "eine", "sie", "erfahrung"],
    "Dutch": ["en", "het", "een", "wij", "voor", "met", "zijn", "jouw", "ervaring", "je"],
    "Danish": ["og", "at", "en", "vi", "med", "som", "har", "erfaring", "til", "du"],
    "Finnish": ["ja", "on", "että", "sekä", "kanssa", "työ", "kokemusta", "meillä", "olet", "tehtävä"],
    "French": ["et", "le", "la", "les", "des", "nous", "vous", "pour", "avec", "expérience"],
}
_ENGLISH = ["and", "the", "to", "of", "with", "you", "for", "our", "we", "experience"]


def _has(text: str, words: list[str]) -> list[str]:
    """Return the words that appear in text as whole words/phrases."""
    found = []
    for w in words:
        if re.search(r"(?<![a-z0-9])" + re.escape(str(w).lower()) + r"(?![a-z0-9])", text):
            found.append(w)
    return found


def ad_language(text: str) -> str:
    """Return 'English' or the name of the other language the ad is mostly written in."""
    words = re.findall(r"[a-zåäöæøéü]+", text.lower())[:400]
    if len(words) < 30:
        return "English"
    count = lambda vocab: sum(1 for w in words if w in vocab)
    english = count(set(_ENGLISH))
    lang, best = max(((name, count(set(v))) for name, v in _FOREIGN.items()), key=lambda x: x[1])
    return lang if best > english * 1.5 and best >= 8 else "English"


_LANGS = r"(swedish|danish|dutch|finnish|german|norwegian|french|spanish|italian|polish)"
_NEED = re.compile(
    r"(fluen\w*|proficien\w*|good (?:command|knowledge) of|working knowledge of|native|business[- ]level|"
    r"professional[- ]level|strong|excellent|very good)\W+(?:\w+\W+){0,4}?" + _LANGS
    + r"|" + _LANGS + r"\W+(?:\w+\W+){0,6}?(required|requirement|is a must|must|mandatory|essential|needed|necessary)",
    re.I)
_SOFT = re.compile(r"advantage|a plus|plus\b|bonus|nice to have|preferred|desirable|beneficial|merit", re.I)


def language_required(text: str) -> str:
    """Return the language a posting requires (not just 'nice to have'), or ''."""
    for sentence in re.split(r"(?<=[.;\n])", text):
        m = _NEED.search(sentence)
        if m and not _SOFT.search(sentence):
            lang = next(g for g in m.groups() if g and g.lower() in
                        ("swedish", "danish", "dutch", "finnish", "german", "norwegian", "french",
                         "spanish", "italian", "polish"))
            return lang.title()
    return ""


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


def unwanted(job: Job, s: dict) -> str:
    """Return a reason if the job is something you never want (Salesforce, niche finance), else ''."""
    text = job.text_blob()
    bad = _has(text, s.get("exclude_anywhere", []))
    if bad:
        return f'mentions "{bad[0]}"'
    fin_words = s.get("finance_words", [])
    in_title = _has(job.title.lower(), fin_words)
    if in_title:
        return f'finance role ("{in_title[0]}" in title)'
    in_text = _has(job.description.lower(), fin_words)
    if len(in_text) >= 3:
        return f"finance-heavy role ({', '.join(in_text[:3])})"
    return ""


_US_STATES = ["alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut", "delaware",
    "florida", "georgia", "hawaii", "idaho", "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine",
    "maryland", "massachusetts", "michigan", "minnesota", "mississippi", "missouri", "montana", "nebraska", "nevada",
    "new hampshire", "new jersey", "new mexico", "new york", "north carolina", "north dakota", "ohio", "oklahoma",
    "oregon", "pennsylvania", "rhode island", "south carolina", "south dakota", "tennessee", "texas", "utah", "vermont",
    "virginia", "washington", "west virginia", "wisconsin", "wyoming"]
_US_RESIDENCY = re.compile(
    r"(reside|residing|located|live|living|based|residents?)\s+(in|within)\s+(the\s+)?(u\.?s\.?a?|united states|us states)\b"
    r"|following (u\.?s\.?\s+)?states|(authori[sz]ed|eligible|legally able) to work in the (u\.?s\.?|united states)"
    r"|u\.?s\.?[- ]based (candidates|applicants|employees)|(within|across) the (continental )?u\.?s\.?\b"
    r"|us citizens?|u\.s\. citizens?|united states citizens?|pst|est time zone|eastern time|pacific time")


def us_limited(text: str) -> str:
    """Returns why a job looks limited to people living in the US, or "" if it doesn't."""
    m = _US_RESIDENCY.search(text)
    if m:
        return m.group(0)
    states = [st for st in _US_STATES if re.search(rf"\b{st}\b", text)]
    if len(states) >= 3:
        return "lists US states: " + ", ".join(states[:3])
    return ""


def eligibility(job: Job, s: dict) -> tuple[str, str]:
    """Label a job Open to India / Bangalore hybrid/office / Visa sponsorship / Check / Not eligible."""
    location = job.location.lower()
    text = job.text_blob()

    support = _has(text, s.get("language_support_words", []))
    lang = ad_language(job.description)
    if lang != "English" and not support:
        return "Not eligible", f"ad is written in {lang}, so the role likely needs {lang}"

    needed = language_required(job.description)
    if needed and not support:
        return "Not eligible", f"requires {needed} and offers no language support"

    blocked = _has(text, s["not_eligible_words"])
    if support:  # a language requirement is fine when they help you learn it
        blocked = [b for b in blocked if not any(l in b for l in ("swedish", "danish", "dutch", "finnish", "german"))]
    limits = _has(text, s.get("restriction_words", []))
    sponsor = _has(text, s["sponsor_words"])
    target = _has(location, s["target_countries"])
    is_remote = bool(job.remote_flag) or "remote" in location or "anywhere" in location
    india_named = _has(location, ["india", "bangalore", "bengaluru", "apac", "asia", "asia pacific"])
    worldwide = _has(location, ["anywhere", "worldwide", "work from anywhere", "global remote", "global"])
    bangalore = _has(location, ["bangalore", "bengaluru"])

    india_phrase = _has(job.description.lower(), ["remote in india", "remote (india)", "remote - india", "india remote",
                               "candidates in india", "based in india", "anywhere in india", "from india",
                               "work from india", "located in india", "within india"])
    only = re.search(r"\(([a-z ]+) only\)|\b([a-z]+) only\b", job.title.lower())
    if only and "india" not in only.group(0):
        return "Not eligible", f'title says "{only.group(0)}"'
    # What the job description says always beats what the job site's location field claims
    if blocked and not india_phrase:
        return "Not eligible", f'description says "{blocked[0]}"'
    if job.verified_region:
        if "worldwide" in location and limits and not india_phrase:
            return "Not eligible", f'listed as worldwide but says "{limits[0]}"'
        return "Open to India", f"job site confirms India is allowed ({job.location})"
    if india_named:
        if bangalore and not is_remote:
            return "Bangalore hybrid/office", f"based in {bangalore[0].title()}, not fully remote"
        if is_remote or _has(location, ["apac", "asia", "asia pacific"]):
            return "Open to India", f'location says "{job.location}"'
        return "Not eligible", f'office in India outside Bangalore ("{job.location}")'
    if india_phrase and (is_remote or not location.strip()):
        return "Open to India", f'posting says "{india_phrase[0]}"'
    if blocked:
        return "Not eligible", f'says "{blocked[0]}"'
    us = us_limited(job.description.lower())
    if us:
        return "Not eligible", f'looks limited to the US ("{us}")'
    if worldwide:
        if limits:
            return "Not eligible", f'listed as worldwide but says "{limits[0]}"'
        return "Check", "listed as worldwide; no time-zone or country limit found - confirm before applying"
    if target and s.get("remote_only"):
        if is_remote and not _has(location, ["hybrid", "office", "on-site", "onsite"]):
            return "Check", f"remote in {target[0].title()}; confirm they hire people living in India"
        return "Not eligible", f"based in {target[0].title()}, not remote (you want remote work from India)"
    if target:
        if sponsor:
            return "Visa sponsorship", f'{target[0].title()} role that mentions "{sponsor[0]}"'
        return "Check", f"based in {target[0].title()}, no sponsorship mentioned - ask the recruiter"
    if not location.strip() or location.strip(" ,-()/") == "remote":
        return "Check", "location not stated - confirm before applying"
    return "Not eligible", f'location "{job.location}" not open to India'
