"""Gemini (Google's free AI tier) for writing personalised outreach drafts.

Every fact in a draft must come from PROFILE below. If Gemini is not set up or fails,
the caller falls back to a plain template, so outreach never stops.
"""
from __future__ import annotations

import json
import time
import os
import re
from typing import Optional

import requests

API = "https://generativelanguage.googleapis.com/v1beta"

PROFILE = """\
Name: Anuptha. Based in Bangalore, India. Senior Product Manager, 11 years in tech (6+ in product).
Approach: finds the right problem before choosing the solution, AI or not; designs where humans stay
in the loop and how quality is tested and measured; prototypes hands-on with Claude Code, Cursor, Kiro.
Portfolio with case studies: https://anupthargowda.github.io
Nielsen Sports (Senior PM, Jun 2024 - Nov 2026):
- Led an LLM-powered Speech AI platform: broadcast analysis from 60+ minutes to under 5;
  20 analysts down to 3 auditors (85% less effort); 97% targeted brand detection accuracy;
  multilingual expansion added US$350K revenue.
- Worked with global analyst teams during rollout to fit AI into daily operations.
- Computer vision pipeline across 2,500 URLs/day: 68 analysts down to 20; vendor errors 30% to 15%,
  internal AI errors 40% to 18%.
- Leading the rebuild of a 20-year-old platform with agentic workflows toward a 95% automation target (in progress).
Halodoc (Associate PM, 2021-2022): AI-driven homepage personalization lifted homepage-to-service
conversion from 16% to 44%; in-app nudges platform with 65% click-through, 22% fewer support tickets.
LifeCell (PM, 2020-2021): 0-to-1 digital self-enrollment, 20% less sales effort, 60% fewer support tickets,
8% more cross-sell revenue.
Earlier: business analyst (MediBuddy, 70+ enterprise clients) and software engineer (2015-2018).
"""

_model_cache: Optional[str] = None


def _key() -> str:
    return os.environ.get("GEMINI_API_KEY", "").strip()


def pick_model(key: str) -> str:
    """Choose a current free 'Flash' text model (names change often, so ask the API)."""
    global _model_cache
    if _model_cache:
        return _model_cache
    resp = requests.get(f"{API}/models", params={"key": key, "pageSize": 200}, timeout=30)
    resp.raise_for_status()
    names = [m["name"] for m in resp.json().get("models", [])
             if "generateContent" in m.get("supportedGenerationMethods", [])]
    bad = ("image", "tts", "audio", "live", "embedding", "vision", "preview", "exp", "thinking")

    def rank(n: str):
        version = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)", n)[:1]] or [0.0]
        return ("flash" in n and "lite" not in n, "flash" in n, version[0])

    usable = [n for n in names if "gemini" in n and not any(b in n for b in bad)]
    if not usable:
        raise RuntimeError("no suitable Gemini model found")
    _model_cache = max(usable, key=rank)
    return _model_cache


_failures = 0   # after 2 failed drafts in one run, stop waiting on Gemini and use templates


def generate_json(prompt: str) -> Optional[dict]:
    """Ask Gemini for a JSON object. Returns None if Gemini is not set up or fails."""
    global _failures
    key = _key()
    if not key or _failures >= 2:
        return None
    last = None
    for attempt in range(3):  # Gemini's free tier is often briefly busy (503): wait and try again
        try:
            model = pick_model(key)
            resp = requests.post(f"{API}/{model}:generateContent", params={"key": key}, timeout=45, json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.6, "responseMimeType": "application/json"},
            })
            if resp.status_code in (429, 500, 503) and attempt < 2:
                time.sleep(10 * (attempt + 1))
                continue
            resp.raise_for_status()
            text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(text)
        except Exception as exc:  # any failure -> template fallback
            last = exc
            if attempt < 2:
                time.sleep(10 * (attempt + 1))
    _failures += 1
    print(f"Gemini not used ({last.__class__.__name__ if last else 'busy'}: {str(last)[:120] if last else ''})")
    return None


def draft_prompt(person: dict, job: dict) -> str:
    return f"""You write short, warm, specific job-search outreach for Anuptha. Use ONLY facts from her profile.
Never invent numbers, titles, skills or experience. Plain English, no buzzwords, no emojis, no flattery.

HER PROFILE:
{PROFILE}

THE JOB: {job['title']} at {job['company']} (location: {job['location']}).
Job description excerpt: {job['description'][:2500]}

THE PERSON: {person.get('name') or 'unknown name'}; role: {person['role']}; title: {person.get('title') or 'unknown'}.

Write for this person's role:
- Hiring manager / founder / product leader: lead with the product problem the job is about and ONE matching result from her profile; ask for a short chat.
- Recruiter / talent: lead with her fit and level for this exact role; {job['eligibility_question']}

Return JSON with exactly these keys:
"linkedin_note": a LinkedIn connection note, at most 190 characters, starting with "Hi {{first name}}," (or "Hi," if no name), naming the role, then her portfolio link https://anupthargowda.github.io, ending with "- Anuptha".
"email_subject": a specific subject line under 70 characters that names the role, e.g. "Senior PM role at X: AI products, 11 yrs in tech".
"email_body": a proper job-search email of 150-200 words, greeting by first name, in 3 short paragraphs: (1) why she is writing and what specifically about this company and role drew her, using facts from the job description; (2) the value she would bring, with ONE or TWO matching results from her profile; (3) a clear ask for a short call, and that her resume is attached on request. Sign off "Anuptha" followed on the next line by her portfolio link https://anupthargowda.github.io.
"follow_up": a LinkedIn message to send after they accept, 60-100 words, including her portfolio link https://anupthargowda.github.io, {job['eligibility_question']}
"""


def rewrite_prompt(current: dict, feedback: str, person: dict, job: dict) -> str:
    return f"""Rewrite Anuptha's outreach drafts based on her feedback. Use ONLY facts from her profile; never invent.
Keep the LinkedIn note at most 190 characters. Keep what she did not ask to change.

HER PROFILE:
{PROFILE}

JOB: {job['title']} at {job['company']}. PERSON: {person.get('name') or 'unknown'} ({person['role']}, {person.get('title') or ''}).

CURRENT DRAFTS (JSON): {json.dumps(current)}

HER FEEDBACK: {feedback}

Return JSON with the same keys: "linkedin_note", "email_subject", "email_body", "follow_up".
"""
