"""Contacts job: for each job worth pursuing, find the hiring manager, CEO / founder and a recruiter.

Writes them to the sheet (email if one is known, otherwise their LinkedIn profile). Sends nothing.
Uses one Google search (SerpApi) per company, so it stops early when searches run low.

    python -m scout.contacts            # up to 25 companies
    python -m scout.contacts 10         # up to 10 companies
"""
from __future__ import annotations

import os
import re
import sys
from datetime import date

import requests

from .outreach import find_contacts, find_email, real_name, searches_left
from .store import open_store

SKIP_STATUS = {"Closed", "Rejected", "Not interested", "Not remote"}
KEEP_SEARCHES = 30          # leave these for the daily job searches
SEARCH_TITLES = ('(CEO OR "chief executive" OR founder OR "co-founder" OR "head of product" OR "director of product" '
                 'OR "VP product" OR "chief product officer" OR CPO OR "group product manager" OR recruiter '
                 'OR "talent acquisition" OR "talent partner")')
ROLE_RULES = [
    ("CEO / founder", re.compile(r"\b(ceo|chief executive|founder|co-founder|cofounder)\b", re.I)),
    ("Recruiter", re.compile(r"\b(recruit\w*|talent|people partner|hr business partner)\b", re.I)),
    ("Hiring manager", re.compile(r"\b(head of product|director.{0,15}product|vp.{0,15}product|vice president.{0,15}product"
                                  r"|chief product|cpo|group product manager|product lead|principal product manager)\b", re.I)),
]
SEARCH_LINK = "https://www.linkedin.com/search/results/people/?keywords="


def role_of(title: str) -> str:
    for role, rule in ROLE_RULES:
        if rule.search(title):
            return role
    return ""


def search_people(company: str, key: str) -> list[tuple[str, str, str, str]]:
    """(role, name, title, LinkedIn link) for people whose public profile mentions the company."""
    resp = requests.get("https://serpapi.com/search.json", timeout=90, params={
        "engine": "google", "q": f'site:linkedin.com/in "{company}" {SEARCH_TITLES}', "num": 20, "api_key": key})
    people = []
    for r in resp.json().get("organic_results", []):
        link, line = r.get("link", ""), r.get("title", "")
        if "linkedin.com/in/" not in link:
            continue
        if company.lower() not in f"{line} {r.get('snippet', '')}".lower():
            continue
        parts = [p.strip() for p in re.split(r"\s[-–|]\s", line.replace("| LinkedIn", "")) if p.strip()]
        if len(parts) < 2 or not real_name(parts[0]):
            continue
        role = role_of(parts[1])
        if role:
            people.append((role, parts[0], parts[1], link.split("?")[0]))
    return people


def cell(people: list[tuple[str, str, str, str]], emails: dict) -> str:
    lines = []
    for _, name, title, link in people[:2]:
        lines.append(f"{name} – {title}\n{emails.get(name) or link}")
    return "\n\n".join(lines)


def fallback(company: str, words: str) -> str:
    return "Not found. Search: " + SEARCH_LINK + requests.utils.quote(f"{company} {words}")


def contacts_for(row: dict, key: str) -> dict:
    company = row["Company"]
    people = search_people(company, key) if key else []
    by_role = {r: [p for p in people if p[0] == r] for r, _ in ROLE_RULES}

    # Names and emails published in the job post itself come first.
    names, post_emails = find_contacts(row.get("Job description (for agents)", ""))
    for n in names:
        if all(n.lower() != p[1].lower() for p in people):
            by_role["Recruiter"].insert(0, ("Recruiter", n, "named in the job post", SEARCH_LINK + requests.utils.quote(f"{n} {company}")))

    emails = {}
    for role in by_role:
        for _, name, _, _ in by_role[role][:1]:
            e = next((x for x in post_emails if name.split()[0].lower() in x), "") or find_email(name, company, row.get("Company website", ""))
            if e:
                emails[name] = e
    out = {
        "Hiring manager": cell(by_role["Hiring manager"], emails) or fallback(company, '"head of product" OR "director of product"'),
        "CEO / founder": cell(by_role["CEO / founder"], emails) or fallback(company, "CEO OR founder"),
        "Recruiter": cell(by_role["Recruiter"], emails) or fallback(company, 'recruiter OR "talent acquisition"'),
        "Contacts checked": date.today().isoformat(),
    }
    general = [e for e in post_emails if e not in emails.values()]
    if general:
        out["Recruiter"] += "\n\nEmail in the job post: " + general[0]
    return out


def wanted(row: dict) -> bool:
    return (row.get("Company") and not row.get("Contacts checked")
            and row.get("Status") not in SKIP_STATUS and row.get("Eligibility") != "Not eligible")


def run(limit: int = 25) -> None:
    store = open_store()
    rows = [r for r in store.rows() if wanted(r)]
    # jobs you applied to (marked Interested) first, then the newest, then the best scores
    rows.sort(key=lambda r: (r.get("Status") not in ("Interested", "Applied", "Outreach ready"),
                             r.get("Priority") != "Priority 1", -int(r.get("Score") or 0)))
    key = os.environ.get("SERPAPI_KEY", "").strip()
    left = searches_left(key) if key else 0
    print(f"Jobs needing contacts: {len(rows)} | searches left this month: {left}")
    done: dict[str, dict] = {}
    for row in rows:
        company = row["Company"].strip()
        if company.lower() not in done:
            if len(done) >= limit:
                break
            use_key = key if left > KEEP_SEARCHES else ""
            if key and not use_key:
                print("Stopping searches: keeping the rest for the daily job search")
            try:
                done[company.lower()] = contacts_for(row, use_key)
            except (requests.RequestException, ValueError) as exc:
                print(f"{company}: search failed ({exc.__class__.__name__}), will retry next run")
                continue
            if use_key:
                left -= 1
        store.update_row(row["_row"], done[company.lower()])
        found = sum(not v.startswith("Not found") for k, v in done[company.lower()].items() if k != "Contacts checked")
        print(f"row {row['_row']} | {company} | {row.get('Job title','')} | roles found: {found}/3")
    print(f"Companies checked: {len(done)}")


if __name__ == "__main__":
    run(int(sys.argv[1]) if len(sys.argv) > 1 else 25)
