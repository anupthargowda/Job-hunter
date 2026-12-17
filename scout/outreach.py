"""Agent 2 - Outreach. Run: python -m scout.outreach

For every job you mark "Interested" in the sheet:
  1. Finds the recruiter / hiring manager named in the posting and any contact email the company published.
  2. Builds LinkedIn search links for the company's recruiters and product leaders (you open them; nothing is scraped).
  3. Writes a LinkedIn connection note (under 300 characters) and a follow-up message from real resume results.
  4. Saves it all to the sheet, sets Status to "Outreach ready" and sends it to your phone.

It never sends anything on LinkedIn or by email. You review and send.
It also reminds you to follow up on jobs marked "Contacted" with no reply after 5 working days.
"""
from __future__ import annotations

import html
import os
import re
from datetime import date, timedelta
from urllib.parse import quote_plus

import requests

from . import notify, store
from .models import clean_text
from .sources.base import USER_AGENT

TRIGGER = {"interested", "approved"}
MAX_PER_DAY = 10
ME = "Anuptha"

# Real results from the resume, picked by what the job is about. (keywords, short line for the note, longer line)
HIGHLIGHTS = [
    (["forward deployed", "customer", "deploy", "implementation", "enterprise", "solutions"],
     "taken AI from pilot to daily use with enterprise teams",
     "At Nielsen Sports I worked hands-on with global analyst teams to roll out AI workflows, "
     "taking a 20-analyst process down to 3 auditors."),
    (["speech", "voice", "audio", "conversation", "llm", "generative", "agent", "agentic", "ai"],
     "built LLM-powered Speech AI used daily by global teams",
     "At Nielsen Sports I led an LLM-powered Speech AI platform that cut broadcast analysis from "
     "60+ minutes to under 5, with 97% detection accuracy, and added US$350K in revenue."),
    (["computer vision", "vision", "image", "video", "detection"],
     "shipped computer vision that cut manual work by 70%",
     "At Nielsen Sports I launched a computer vision pipeline across 2,500 URLs a day that reduced "
     "manual operations from 68 analysts to 20."),
    (["growth", "personalization", "personalisation", "conversion", "engagement", "consumer", "health"],
     "grown conversion from 16% to 44% with personalization",
     "At Halodoc I led AI-driven personalization that lifted homepage-to-service conversion from 16% to 44%, "
     "and built an in-app nudges platform with a 65% click-through rate."),
    (["platform", "0 to 1", "zero to one", "rebuild", "modernization", "workflow", "automation"],
     "rebuilt a 20-year-old platform with agentic workflows",
     "At Nielsen Sports I'm leading the rebuild of a 20-year-old media valuation platform with agentic "
     "workflows, aiming for 95% end-to-end automation."),
]

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_SKIP_EMAIL = ("noreply", "no-reply", "donotreply", "privacy", "gdpr", "legal", "accessibility",
               "accommodation", "example.com", "sentry", "support@", "info@", "press@", "security@")
_NAME_CUE = re.compile(
    r"(?i:recruit(?:er|ing manager|ment partner|ing partner)|talent (?:acquisition|partner)|hiring manager|"
    r"head of product|contact person|your contact|reach out to|questions\?? (?:contact|reach out to))"
    r"[\s:,\-–]*(?:is\s+|will be\s+)?([A-Z][a-zà-ÿ]+(?:[\s-][A-Z][a-zà-ÿ]+){1,2})")


GENERAL = ("shipped AI and growth products used by teams worldwide",
           "At Nielsen Sports I built AI products that cut analyst effort by 85% and added US$350K in revenue, "
           "and at Halodoc I grew service conversion from 16% to 44%.")


def pick_highlight(text: str) -> tuple[str, str]:
    """Pick the resume result closest to the job; a general one when nothing matches well."""
    t = text.lower()
    best, best_hits = (None, GENERAL[0], GENERAL[1]), 1
    for keys, short, long in HIGHLIGHTS:
        hits = sum(1 for k in keys if re.search(r"(?<![a-z])" + re.escape(k) + r"(?![a-z])", t))
        if hits > best_hits:
            best, best_hits = (keys, short, long), hits
    return best[1], best[2]


def find_contacts(text: str) -> tuple[list[str], list[str]]:
    """Names and emails the posting itself publishes."""
    names = []
    for m in _NAME_CUE.finditer(text):
        name = m.group(1).strip()
        if name not in names and not name.lower().startswith(("the ", "our ", "we ")):
            names.append(name)
    emails = []
    for e in _EMAIL.findall(text):
        e = e.strip(".").lower()
        if not any(s in e for s in _SKIP_EMAIL) and e not in emails:
            emails.append(e)
    return names[:3], emails[:3]


def linkedin_links(company: str, names: list[str]) -> list[tuple[str, str]]:
    base = "https://www.linkedin.com/search/results/people/?keywords="
    links = [(f"{n} ({company})", base + quote_plus(f"{n} {company}")) for n in names]
    links.append(("Recruiters", base + quote_plus(f"{company} recruiter OR \"talent acquisition\"")))
    links.append(("Product leaders", base + quote_plus(f"{company} \"head of product\" OR \"director of product\"")))
    return links


_PROFILE = re.compile(r"^(?P<name>[^-–|]+?)\s*[-–]\s*(?P<title>[^|]+?)(?:\s*[-–|]\s*LinkedIn)?$")
HIRING_TITLES = '("head of product" OR "director of product" OR "VP product" OR "vice president product" OR "product lead" OR "group product manager" OR founder OR "co-founder" OR CPO)'
RECRUITER_TITLES = '(recruiter OR "talent acquisition" OR "talent partner" OR "people partner")'


def searches_left(key: str) -> int:
    """How many SerpApi searches remain this month (checking does not use one)."""
    try:
        resp = requests.get("https://serpapi.com/account.json", params={"api_key": key}, timeout=30)
        return int(resp.json().get("total_searches_left", resp.json().get("plan_searches_left", 0)))
    except (requests.RequestException, ValueError, TypeError):
        return 0


def find_people(company: str, key: str) -> list[tuple[str, str, str, str]]:
    """Public LinkedIn profiles of the company's product leaders and recruiters, via Google.

    Returns (role, name, title, profile link). Uses 2 searches.
    """
    people = []
    for role, titles in (("Hiring manager", HIRING_TITLES), ("Recruiter", RECRUITER_TITLES)):
        try:
            resp = requests.get("https://serpapi.com/search.json", timeout=90, params={
                "engine": "google", "q": f'site:linkedin.com/in "{company}" {titles}', "num": 10, "api_key": key})
            results = resp.json().get("organic_results", [])
        except (requests.RequestException, ValueError):
            continue
        found = 0
        for r in results:
            link, title_line = r.get("link", ""), r.get("title", "")
            if "linkedin.com/in/" not in link:
                continue
            text = f"{title_line} {r.get('snippet', '')}".lower()
            if company.lower() not in text:
                continue  # profile does not mention this company
            parts = [p.strip() for p in re.split(r"\s[-–|]\s", title_line.replace("| LinkedIn", "")) if p.strip()]
            if len(parts) < 2:
                continue
            name, job_title = parts[0], parts[1]
            if len(name.split()) > 4:
                continue
            people.append((role, name, job_title, link.split("?")[0]))
            found += 1
            if found == 3:
                break
    return people


def connection_note(first_name: str, title: str, company: str, short: str) -> str:
    hi = f"Hi {first_name}," if first_name else "Hi,"
    note = (f"{hi} I'm a Senior PM in Bangalore and have {short}. I'm interested in the {title} role at "
            f"{company} and would love to connect. - {ME}")
    if len(note) > 300:
        note = f"{hi} Senior PM here; I've {short}. Keen on the {title[:60]} role at {company}. Would love to connect. - {ME}"
    return note[:300]


def follow_up(first_name: str, title: str, company: str, long: str, abroad_no_salary: bool,
              ask_india: bool = False) -> str:
    hi = f"Hi {first_name}," if first_name else "Hi,"
    lines = [
        f"{hi} thanks for connecting!",
        f"I'm applying for the {title} role at {company}. {long}",
        "I start with the user's real problem and choose the simplest solution that works, AI or not, "
        "and I design where people stay in the loop and how quality is measured.",
    ]
    if ask_india:
        lines.append("I'm based in Bangalore. Could you confirm whether the role is open to candidates working from India?")
    if abroad_no_salary:
        lines.append("Could you share the salary range for this role and whether relocation and visa support are offered?")
    lines.append("I'd love a short chat if you think there's a fit. Happy to share my resume.")
    lines.append(f"Thanks, {ME}")
    return "\n\n".join(lines)


def fetch_description(url: str) -> str:
    """For older rows that don't have the description saved: read the posting page's text."""
    if not url:
        return ""
    try:
        resp = requests.get(url, timeout=30, headers={"User-Agent": USER_AGENT})
        if resp.ok:
            body = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", resp.text)
            return clean_text(body)[:8000]
    except requests.RequestException:
        pass
    return ""


def _send_job(row: dict, names, emails, links, note, follow, people=()) -> None:
    e = html.escape
    parts = [f"<b>Outreach ready: {e(row['Job title'])}</b> - {e(row['Company'])}",
             f'<a href="{e(row["Job link"], quote=True)}">Job posting</a>']
    if names:
        parts.append("Named in the posting: " + e(", ".join(names)))
    if emails:
        parts.append("Published email: " + e(", ".join(emails)))
    for role, name, title, link in people:
        parts.append(f'{e(role)}: <a href="{e(link, quote=True)}">{e(name)}</a> - {e(title)}')
    parts.append("Find people on LinkedIn: " + " · ".join(f'<a href="{e(u, quote=True)}">{e(label)}</a>' for label, u in links))
    parts.append(f"\n<b>Connection note</b> ({len(note)}/300 characters) - copy and paste:\n<code>{e(note)}</code>")
    notify._send("\n".join(parts))
    notify._send(f"<b>Follow-up after they accept</b> ({e(row['Company'])}):\n<code>{e(follow)}</code>")


def run() -> None:
    db = store.open_store()
    rows = db.rows()
    today = date.today()
    done = 0

    for row in rows:
        if row["Status"].strip().lower() not in TRIGGER or done >= MAX_PER_DAY:
            continue
        text = row.get("Job description (for agents)") or fetch_description(row["Job link"])
        names, emails = find_contacts(text)
        people = []
        key = os.environ.get("SERPAPI_KEY", "").strip()
        if key and searches_left(key) > 20:   # keep a margin for the daily job searches
            people = find_people(row["Company"], key)
        links = linkedin_links(row["Company"], names)
        short, long = pick_highlight(f"{row['Job title']} {text}")
        managers = [p for p in people if p[0] == "Hiring manager"]
        first = names[0].split()[0] if names else (managers[0][1].split()[0] if managers else "")
        loc = row["Location"].lower()
        remote = any(w in loc for w in ("remote", "anywhere", "worldwide", "global"))
        relocation = not remote and not any(w in loc for w in ("india", "bengaluru", "bangalore"))
        ask_india = remote and row["Eligibility"] in ("Check", "Unclear")
        note = connection_note(first, row["Job title"], row["Company"], short)
        follow = follow_up(first, row["Job title"], row["Company"], long,
                           abroad_no_salary=relocation and not row["Salary"], ask_india=ask_india)
        contact_lines = [f"Named in posting: {n}" for n in names]
        contact_lines += [f"{role}: {name}, {title} - {link}" for role, name, title, link in people]
        db.update_row(row["_row"], {
            "Recruiter / hiring manager": "\n".join(contact_lines) or "No one found - use the LinkedIn search links",
            "Recruiter LinkedIn search": "\n".join(f"{label}: {u}" for label, u in links),
            "Contact email": ", ".join(emails),
            "Draft note": note,
            "Follow-up message": follow,
            "Outreach date": today.isoformat(),
            "Status": "Outreach ready",
        })
        _send_job(row, names, emails, links, note, follow, people)
        done += 1
        print(f"Outreach ready: {row['Job title']} | {row['Company']} | named {names} | emails {emails} | "
              f"people found {[(p[0], p[1], p[2]) for p in people]}")

    reminders = 0
    for row in rows:
        when = row.get("Outreach date", "")
        if row["Status"].strip().lower() != "contacted" or not when[:10] or "reminded" in when:
            continue
        try:
            sent = date.fromisoformat(when[:10])
        except ValueError:
            continue
        if today - sent >= timedelta(days=7):  # about 5 working days
            notify._send(f"<b>Follow-up reminder</b>: no update on {html.escape(row['Job title'])} at "
                         f"{html.escape(row['Company'])} since {sent:%d %b}. Send the follow-up message from your sheet, "
                         f"or change the Status if you heard back.")
            db.update_row(row["_row"], {"Outreach date": f"{when} · reminded {today.isoformat()}"})
            reminders += 1

    print(f"Agent 2: {done} job(s) prepared for outreach, {reminders} follow-up reminder(s)")


if __name__ == "__main__":
    run()
