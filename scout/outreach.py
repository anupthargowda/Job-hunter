"""Agent 2 - Outreach. Run: python -m scout.outreach

For every job you mark "Interested" in the sheet:
  1. Finds the recruiter / hiring manager named in the posting and any contact email the company published.
  2. Builds LinkedIn search links for the company's recruiters and product leaders (you open them; nothing is scraped).
  3. Writes a LinkedIn connection note (under 200 characters) and a follow-up message from real resume results.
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

import uuid

from . import ai, notify, store
from .models import clean_text
from .sources.base import USER_AGENT

TRIGGER = {"interested", "approved"}
MAX_PER_DAY = 10
# Drafts go to the Outreach tab. Set outreach_telegram: true in config/settings.yaml to also get them on Telegram.
def _telegram_on() -> bool:
    try:
        import yaml
        return bool((yaml.safe_load(open("config/settings.yaml")) or {}).get("outreach_telegram", False))
    except (OSError, ImportError):
        return False


TELEGRAM = _telegram_on()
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
        if name not in names and real_name(name) and not name.lower().startswith(("the ", "our ", "we ")):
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
            if not real_name(name):
                continue
            people.append((role, name, job_title, link.split("?")[0]))
            found += 1
            if found == 3:
                break
    return people


PORTFOLIO = "https://anupthargowda.github.io"

_NOT_NAMES = {"search", "linkedin", "jobs", "job", "hiring", "careers", "recruiter", "recruiting", "talent",
              "people", "team", "profile", "home", "login", "sign", "remote", "seo", "social", "media", "marketing",
              "product", "manager", "management", "sales", "senior", "lead", "head", "director", "engineering",
              "design", "data", "growth", "content", "support", "customer", "operations", "hr", "office", "global"}


def real_name(name: str) -> bool:
    """True for something that looks like a person's name, e.g. 'Shalini Rajput', not 'search'."""
    words = [w for w in re.split(r"[\s.]+", name.strip()) if w]
    if not 2 <= len(words) <= 4:
        return False
    if any(w.lower() in _NOT_NAMES for w in words):
        return False
    if any(re.search(r"[a-z][A-Z]", w) and not re.match(r"^(Mc|Mac|De|Di|Le|La|O')", w) for w in words):
        return False   # made-up handles like 'SaphirePuma'
    return all(w[0].isupper() and w.replace("-", "").replace("'", "").isalpha() for w in words)


NOTE_LIMIT = 200   # LinkedIn free accounts allow 200 characters in a connection note


def short_title(title: str, company: str, limit: int) -> str:
    """'Computacenter - Product Manager - Automation & AI' -> 'Product Manager - Automation & AI', cut at a word."""
    t = re.sub(r"\s*\((?:f/m/d|m/f/d|m/w/d|w/m/d|all genders)\)", "", title, flags=re.I)
    if company and t.lower().startswith(company.lower()):
        t = t[len(company):].lstrip(" -–|:")
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) <= limit:
        return t
    cut = t[:limit].rsplit(" ", 1)[0].rstrip(" -–,&/")
    return cut


def connection_note(first_name: str, title: str, company: str, short: str) -> str:
    hi = f"Hi {first_name}," if first_name else "Hi,"
    company = re.sub(r"^\d+\s+", "", company).rstrip(". ")
    title = short_title(title, company, 60)
    options = [
        f"{hi} Senior PM, I've {short}. Applied for the {title} role at {company}. Would love to connect. {PORTFOLIO} - {ME}",
        f"{hi} Senior PM in AI products. Applied for the {title} role at {company}. Would love to connect. {PORTFOLIO} - {ME}",
        f"{hi} Senior PM in AI products. Applied for the {short_title(title, company, 35)} role at {company}. Would love to connect. {PORTFOLIO} - {ME}",
        f"{hi} applied for the {short_title(title, company, 30)} role at {company}. Would love to connect. {PORTFOLIO} - {ME}",
    ]
    return next((n for n in options if len(n) <= NOTE_LIMIT), options[-1][:NOTE_LIMIT])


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
    lines.append(f"I'd love a short chat if you think there's a fit. My case studies are at {PORTFOLIO}, and I'm happy to share my resume.")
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


def eligibility_question(location: str, eligibility: str, salary: str) -> str:
    loc = location.lower()
    remote = any(w in loc for w in ("remote", "anywhere", "worldwide", "global"))
    in_india = any(w in loc for w in ("india", "bengaluru", "bangalore"))
    if remote and eligibility in ("Check", "Unclear"):
        return "politely ask whether the role is open to candidates working from India."
    if not remote and not in_india:
        extra = "the salary range and " if not salary else ""
        return f"politely ask about {extra}whether relocation and visa support are offered."
    return "do not ask about eligibility or visas."


def template_drafts(person: dict, job: dict) -> dict:
    """Plain drafts used when Gemini is not available."""
    first = (person.get("name") or "").split()[0] if person.get("name") else ""
    short, long = pick_highlight(f"{job['title']} {job['description']}")
    ask_india = "India" in job["eligibility_question"]
    ask_visa = "visa" in job["eligibility_question"]
    follow = follow_up(first, job["title"], job["company"], long, abroad_no_salary=ask_visa, ask_india=ask_india)
    hi = f"Hi {first}," if first else "Hi,"
    body = (f"{hi}\n\nI'm a Senior Product Manager in Bangalore and I'm applying for the {job['title']} role at "
            f"{job['company']}. {long}\n\nI'd value a short conversation about the team and the role, and I'm happy "
            f"to share my resume.\n\nThanks,\nAnuptha\nPortfolio: https://anupthargowda.github.io")
    return {"linkedin_note": connection_note(first, job["title"], job["company"], short),
            "email_subject": f"{job['title']} at {job['company']} - Anuptha (Senior PM, AI products)",
            "email_body": body, "follow_up": follow}


def fit_note(note: str) -> str:
    """LinkedIn allows 200 characters in a connection note (free account). The portfolio link always stays in."""
    note = (note or "").strip()
    if PORTFOLIO not in note:
        body = re.sub(r"\s*-\s*Anuptha\s*$", "", note).rstrip(" .")
        note = f"{body}. {PORTFOLIO} - Anuptha"
    if len(note) <= NOTE_LIMIT:
        return note
    tail = f" {PORTFOLIO} - Anuptha"
    body = note[: note.index(PORTFOLIO)].rstrip(" .")
    room = NOTE_LIMIT - len(tail) - 1
    cut = body[:room].rsplit(". ", 1)[0].rstrip(" .")
    if len(cut) > room:
        cut = body[:room].rsplit(" ", 1)[0]
    return (cut + "." + tail)[:NOTE_LIMIT]


def tidy_outreach() -> None:
    """Fix two odd job titles, mark fake contacts Skipped, and refresh the old Telegram text column."""
    db = store.open_store()
    tab = store.open_outreach_tab(db)
    for r in tab.rows():
        if r.get("Status") not in ("Draft ready", "Awaiting approval"):
            continue
        changes = {}
        note = r.get("LinkedIn note", "")
        new = note.replace("Product Manager Remote · Bangalore, India role", "Product Manager role")
        new = new.replace("Lead Product Manager — role at ESA- Jones Lang LaSalle Property Consultants (India) Pvt Ltd",
                          "Lead Product Manager role at JLL")
        if new != note:
            changes["LinkedIn note"] = new
        if r.get("Person") and not real_name(r["Person"]):
            changes["Status"] = "Skipped"
        if r.get("Telegram message"):
            changes["Telegram message"] = ""
        if changes:
            tab.update_row(r["_row"], changes)
            print(f"tidied | {r['Company']} | {r['Person']} | {', '.join(changes)} | {changes.get('LinkedIn note', '')}")


def shorten_notes(redo_all: bool = True) -> None:
    """Make existing Outreach-tab connection notes fit 200 characters."""
    db = store.open_store()
    tab = store.open_outreach_tab(db)
    n = 0
    for r in tab.rows():
        note = r.get("LinkedIn note", "")
        if r.get("Status") in ("Draft ready", "Awaiting approval") and (redo_all or len(note) > NOTE_LIMIT):
            first = r["Person"].split()[0] if r.get("Person") and real_name(r["Person"]) else ""
            short, _ = pick_highlight(r.get("Job title", ""))
            new = connection_note(first, r["Job title"], r["Company"], short)
            tab.update_row(r["_row"], {"LinkedIn note": new})
            n += 1
            print(f"{r['Company']} | {r['Person']} | {len(new)} chars | {new}")
    print(f"Shortened {n} notes")


def make_drafts(person: dict, job: dict) -> tuple[dict, str]:
    drafts = ai.generate_json(ai.draft_prompt(person, job))
    source = "Gemini"
    if not drafts or not all(drafts.get(k) for k in ("linkedin_note", "email_subject", "email_body", "follow_up")):
        drafts, source = template_drafts(person, job), "template"
    drafts["linkedin_note"] = fit_note(drafts["linkedin_note"])
    return drafts, source


def draft_message(item: dict) -> str:
    e = html.escape
    who = item["Person"] or "No one found yet"
    lines = [f"<b>{e(item['Company'])} · {e(item['Job title'])}</b>",
             f"To: <b>{e(who)}</b>" + (f" - {e(item['Person title'])}" if item["Person title"] else "")
             + f" ({e(item['Role'])})"]
    if item["Email"]:
        lines.append(f"📧 <b>Email draft</b>. Approve sends it from your Gmail to {e(item['Email'])}")
        lines.append(f"\n<b>Subject:</b> {e(item['Email subject'])}\n\n{e(item['Email body'])}")
    else:
        lines.append("🔗 <b>LinkedIn draft</b>. No email found, so this one is for LinkedIn. "
                     "Tap <b>Open profile</b> below, then Connect, Add a note, and paste.")
        lines.append(f"\n<b>Connection note</b> ({len(item['LinkedIn note'])}/200), tap to copy:\n"
                     f"<code>{e(item['LinkedIn note'])}</code>")
        lines.append(f"\n<b>Message once they accept</b>, tap to copy:\n<code>{e(item['Follow-up message'])}</code>")
    lines.append(f"\nVersion {item['Version']}. Tap ✏️ Change and reply with what to change.")
    return "\n".join(lines)


def people_from_sheet(row: dict) -> list[dict]:
    """Contacts the contacts job already put in the Jobs tab (no extra searches needed)."""
    people = []
    for col, role in (("Hiring manager", "Hiring manager"), ("CEO / founder", "CEO / founder"), ("Recruiter", "Recruiter")):
        cell = row.get(col, "") or ""
        if not cell or cell.startswith("Not found"):
            continue
        for block in cell.split("\n\n"):
            lines = [l.strip() for l in block.splitlines() if l.strip()]
            if len(lines) < 2 or " – " not in lines[0]:
                continue
            name, title = lines[0].split(" – ", 1)
            contact = lines[1]
            people.append({"name": name, "role": role, "title": title,
                           "linkedin": contact if contact.startswith("http") else "",
                           "email": contact if "@" in contact and not contact.startswith("http") else ""})
            break   # one person per role
    return people


def people_for_job(row: dict, text: str) -> list[dict]:
    from_sheet = people_from_sheet(row)
    if from_sheet:
        return from_sheet
    names, emails = find_contacts(text)
    people = [{"name": n, "role": "Contact named in the posting", "title": "", "linkedin": "",
               "email": emails[0] if emails and n.split()[0].lower() in emails[0] else ""} for n in names]
    key = os.environ.get("SERPAPI_KEY", "").strip()
    if key and searches_left(key) > 20:   # keep a margin for the daily job searches
        for role, name, title, link in find_people(row["Company"], key):
            if all(name.lower() != p["name"].lower() for p in people):
                people.append({"name": name, "role": role, "title": title, "linkedin": link, "email": ""})
    # keep the 3 most useful: someone named in the posting, then a hiring manager, then a recruiter
    order = {"Contact named in the posting": 0, "Hiring manager": 1, "Recruiter": 2}
    people.sort(key=lambda p: order.get(p["role"], 3))
    chosen, roles = [], set()
    for p in people:
        if len(chosen) == 3:
            break
        if p["role"] in roles and len(people) > 3:
            continue
        chosen.append(p)
        roles.add(p["role"])
    for p in people:
        if len(chosen) < 3 and p not in chosen:
            chosen.append(p)
    general = [e for e in emails if all(e != p["email"] for p in chosen)]
    if general and chosen and not any(p["email"] for p in chosen):
        chosen[0]["email"] = general[0]
    search = linkedin_links(row["Company"], [])
    for p in chosen:
        if not p["linkedin"]:
            p["linkedin"] = linkedin_links(row["Company"], [p["name"]])[0][1] if p["name"] else search[0][1]
    if not chosen:
        chosen = [{"name": "", "role": "Recruiter (search)", "title": "", "linkedin": search[0][1],
                   "email": emails[0] if emails else ""}]
    for p in chosen:
        if not p["email"] and p["name"]:
            p["email"] = find_email(p["name"], row["Company"], row.get("Company website", ""))
    return chosen


def find_email(name: str, company: str, website: str = "") -> str:
    """A person's work email from Hunter.io (free plan: about 25 lookups a month).
    Only returns addresses Hunter is fairly confident about. Empty when not set up or not found."""
    key = os.environ.get("HUNTER_API_KEY", "").strip()
    words = name.split()
    if not key or len(words) < 2:
        return ""
    params = {"first_name": words[0], "last_name": words[-1], "api_key": key}
    domain = re.sub(r"^https?://(www\.)?", "", website or "").split("/")[0]
    if domain:
        params["domain"] = domain
    else:
        params["company"] = company
    try:
        data = requests.get("https://api.hunter.io/v2/email-finder", params=params, timeout=30).json().get("data") or {}
    except (requests.RequestException, ValueError):
        return ""
    if data.get("email") and (data.get("score") or 0) >= 70:
        print(f"Email found for {name}: confidence {data.get('score')}")
        return data["email"]
    return ""


def paused_until() -> str:
    """config/pause_outreach.txt can hold a date (YYYY-MM-DD). Agent 2 does nothing up to and including that day."""
    try:
        return open("config/pause_outreach.txt").read().strip()[:10]
    except OSError:
        return ""


def run(max_people: int = MAX_PER_DAY) -> None:
    until = paused_until()
    if until and date.today().isoformat() <= until and not os.environ.get("PYTEST_CURRENT_TEST"):
        print(f"Agent 2 is paused until the end of {until}. No drafts made.")
        return
    db = store.open_store()
    tab = store.open_outreach_tab(db)
    rows = db.rows()
    today = date.today().isoformat()
    made = 0

    for row in rows:
        if row["Status"].strip().lower() not in TRIGGER or made >= max_people or row.get("Outreach date"):
            continue
        text = row.get("Job description (for agents)") or fetch_description(row["Job link"])
        job = {"title": row["Job title"], "company": row["Company"], "location": row["Location"],
               "description": text,
               "eligibility_question": eligibility_question(row["Location"], row["Eligibility"], row["Salary"])}
        people = people_for_job(row, text)
        new_items = []
        for person in people[: max_people - made]:
            drafts, source = make_drafts(person, job)
            item = {
                "ID": uuid.uuid4().hex[:8], "Status": "Awaiting approval", "Company": row["Company"],
                "Job title": row["Job title"], "Person": person["name"], "Role": person["role"],
                "Person title": person["title"], "LinkedIn": person["linkedin"], "Email": person["email"],
                "LinkedIn note": drafts["linkedin_note"], "Email subject": drafts["email_subject"],
                "Email body": drafts["email_body"], "Follow-up message": drafts["follow_up"],
                "Version": "1", "My feedback": "", "Created": today, "Updated": today, "Sent": "",
                "Job ID": row["Job ID"], "Job link": row["Job link"],
            }
            if TELEGRAM:
                item["Telegram message"] = notify.send_with_buttons(draft_message(item), item["ID"], "" if item["Email"] else item["LinkedIn"])
            else:
                item["Status"], item["Telegram message"] = "Draft ready", ""
            new_items.append(item)
            made += 1
            print(f"Draft ({source}) for {item['Person'] or 'search'} ({item['Role']}) at {row['Company']}")
        tab.append(new_items)
        db.update_row(row["_row"], {   # your Status stays as you set it
            "Outreach date": today,
            "Recruiter / hiring manager": "\n".join(f"{p['role']}: {p['name'] or '-'} {p['title']}".strip()
                                                    for p in people),
            "Recruiter LinkedIn search": "\n".join(f"{l}: {u}" for l, u in linkedin_links(row["Company"], [])),
            "Contact email": ", ".join(p["email"] for p in people if p["email"]),
            "Draft note": "See the Outreach tab (one row per person)",
        })

    reminders = 0
    for row in rows:
        when = row.get("Outreach date", "")
        if row["Status"].strip().lower() != "contacted" or not when[:10] or "reminded" in when:
            continue
        try:
            sent = date.fromisoformat(when[:10])
        except ValueError:
            continue
        if TELEGRAM and date.today() - sent >= timedelta(days=7):  # about 5 working days
            notify._send(f"<b>Follow-up reminder</b>: no update on {html.escape(row['Job title'])} at "
                         f"{html.escape(row['Company'])} since {sent:%d %b}. The follow-up messages are in the "
                         f"Outreach tab, or change the Status if you heard back.")
            db.update_row(row["_row"], {"Outreach date": f"{when} · reminded {date.today().isoformat()}"})
            reminders += 1

    print(f"Agent 2: {made} personalised draft(s) sent for approval, {reminders} follow-up reminder(s)")


if __name__ == "__main__":
    run()
