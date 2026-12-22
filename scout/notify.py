"""Send the daily shortlist and error alerts to Telegram."""
from __future__ import annotations

import html
import os
import re

import requests

from .models import Job

MAX_LEN = 3900  # Telegram's limit is 4096 characters per message


def _send(text: str) -> bool:
    raw_token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    found = re.search(r"(\d{6,}:[A-Za-z0-9_-]{20,})", raw_token)   # accepts the token even inside a link or with "bot" in front
    token = found.group(1) if found else raw_token.strip()
    chat_id = re.sub(r"[^0-9-]", "", os.environ.get("TELEGRAM_CHAT_ID", ""))
    if not (token and chat_id):
        print("\n--- Telegram not set up; message would be: ---\n" + text)
        return False
    resp = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True},
        timeout=20,
    )
    if not resp.ok:
        print(f"Telegram error {resp.status_code}: {resp.text[:200]}")
    return resp.ok


def send_with_buttons(text: str, item_id: str, open_url: str = "") -> str:
    """Send a draft with Approve / Change / Skip buttons. Returns Telegram's message id ('' if not sent)."""
    raw_token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    found = re.search(r"(\d{6,}:[A-Za-z0-9_-]{20,})", raw_token)
    token = found.group(1) if found else raw_token.strip()
    chat_id = re.sub(r"[^0-9-]", "", os.environ.get("TELEGRAM_CHAT_ID", ""))
    if not (token and chat_id):
        print("\n--- Telegram not set up; draft would be: ---\n" + text)
        return ""
    keyboard = {"inline_keyboard": [[
        {"text": "✅ Approve", "callback_data": f"ok|{item_id}"},
        {"text": "✏️ Change", "callback_data": f"ed|{item_id}"},
        {"text": "❌ Skip", "callback_data": f"sk|{item_id}"},
    ]]}
    if open_url.startswith("https://"):
        keyboard["inline_keyboard"].append([{"text": "🔗 Open profile", "url": open_url}])
    resp = requests.post(f"https://api.telegram.org/bot{token}/sendMessage", timeout=20, json={
        "chat_id": chat_id, "text": text[:MAX_LEN], "parse_mode": "HTML",
        "disable_web_page_preview": True, "reply_markup": keyboard})
    if not resp.ok:
        print(f"Telegram error {resp.status_code}: {resp.text[:200]}")
        return ""
    return str(resp.json().get("result", {}).get("message_id", ""))


def _job_line(i: int, job: Job) -> str:
    e = html.escape
    parts = [f"<b>{i}. {e(job.title)}</b> - {e(job.company)}",
             f"Score {job.score}/10 · {e(job.eligibility)} · {e(job.location or 'location not stated')}",
             f"Posted {job.posted.date().isoformat() if job.posted else 'date unknown'}"]
    if job.salary:
        parts.append(f"Salary: {e(job.salary)}")
    parts.append(e(job.fit_reason))
    if job.gaps:
        parts.append(f"Gaps: {e(job.gaps)}")
    parts.append(f'<a href="{e(job.url, quote=True)}">Open posting</a> · via {e(job.source)}')
    return "\n".join(parts)


def send_digest(shortlist: list[Job], stats: dict) -> None:
    header = (f"<b>Job Scout · {stats['date']}</b>\n"
              f"{stats['new']} new jobs checked · {stats['kept']} saved · {len(shortlist)} on today's shortlist")
    if not shortlist:
        _send(header + "\n\nNo confirmed matches scored 7+ today. Jobs marked 'Check eligibility' are in your sheet.")
        return
    messages, current = [], header
    for i, job in enumerate(shortlist, 1):
        block = "\n\n" + _job_line(i, job)
        if len(current) + len(block) > MAX_LEN:
            messages.append(current)
            current = block.strip()
        else:
            current += block
    messages.append(current)
    for m in messages:
        _send(m)


def send_errors(errors: list[str]) -> None:
    if errors:
        body = "\n".join(f"• {html.escape(err)}" for err in errors[:20])
        _send(f"<b>Job Scout: {len(errors)} source problem(s)</b>\n{body}")
