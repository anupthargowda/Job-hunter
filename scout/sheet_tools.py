"""Small helpers to look at or change the Jobs sheet from a chat, without a laptop.

  python -m scout.sheet_tools list                     print every job with its links
  python -m scout.sheet_tools set "Sortly" "Applied"   set Status on every row whose
                                                       company or title contains the text
"""
import sys

from scout.store import STATUSES, open_outreach_tab, open_store


def list_jobs() -> None:
    store = open_store()
    for r in store.rows():
        print(" | ".join([str(r["_row"]), r.get("Status", ""), r.get("Score", ""), r.get("Company", ""),
                          r.get("Job title", ""), r.get("Eligibility", ""), r.get("Location", ""),
                          r.get("Date posted", ""), r.get("Apply link", "") or r.get("Job link", "")]))


def set_status(match: str, status: str) -> int:
    if status not in STATUSES:
        raise SystemExit(f"Unknown status '{status}'. Use one of: {', '.join(STATUSES)}")
    store = open_store()
    needle = match.lower().strip()
    hits = 0
    for r in store.rows():
        hay = f"{r.get('Company', '')} {r.get('Job title', '')}".lower()
        if needle and needle in hay:
            store.update_row(r["_row"], {"Status": status})
            print(f"row {r['_row']}: {r.get('Company')} | {r.get('Job title')} -> {status}")
            hits += 1
    print(f"{hits} row(s) updated")
    return hits


def redo_outreach() -> None:
    """Retire drafts still waiting for approval and put their jobs back to Interested, so the
    next outreach run writes fresh drafts. Drafts already approved, sent or skipped are untouched."""
    store = open_store()
    tab = open_outreach_tab(store)
    job_ids = set()
    for r in tab.rows():
        if r.get("Status") in ("Awaiting approval", "Changes requested"):
            tab.update_row(r["_row"], {"Status": "Replaced"})
            job_ids.add(r.get("Job ID", ""))
            print(f"replaced draft for {r.get('Person')} at {r.get('Company')}")
    for r in store.rows():
        if r.get("Job ID") in job_ids and r.get("Status") == "Outreach ready":
            store.update_row(r["_row"], {"Status": "Interested"})
            print(f"job back to Interested: {r.get('Company')} | {r.get('Job title')}")


def cleanup(preview: bool = False) -> None:
    """Remove jobs you haven't acted on that the current rules say aren't for you
    (for example US-only roles or on-site jobs abroad). Rows you've touched are kept."""
    from scout import filters, main
    from scout.models import Job
    settings = main.load_settings()
    store = open_store()
    drop = []
    for r in store.rows():
        if r.get("Status") not in ("Check eligibility", "New", "Shortlisted"):
            continue
        job = Job(title=r.get("Job title", ""), company=r.get("Company", ""), source=r.get("Source", ""),
                  url=r.get("Job link", ""), location=r.get("Location", ""),
                  description=r.get("Job description (for agents)", ""))
        label, why = filters.eligibility(job, settings)
        if preview and label != "Not eligible":
            print(f"kept: {r.get('Company')} | {r.get('Job title')} | {r.get('Location')} | {label} | "
                  f"description {len(job.description)} chars | {job.description[:0]}")
        if label == "Not eligible":
            drop.append((r["_row"], r.get("Company"), r.get("Job title"), why))
    for row, company, title, why in sorted(drop, reverse=True):
        if not preview:
            store.ws.delete_rows(row)
        print(f"{'would remove' if preview else 'removed'}: {company} | {title} ({why})")
    print(f"{len(drop)} job(s) {'would be removed' if preview else 'removed'}")


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "list":
        list_jobs()
    elif len(sys.argv) >= 2 and sys.argv[1] == "cleanup-preview":
        cleanup(preview=True)
    elif len(sys.argv) >= 2 and sys.argv[1] == "cleanup":
        cleanup()
    elif len(sys.argv) >= 2 and sys.argv[1] == "redo-outreach":
        redo_outreach()
    elif len(sys.argv) >= 4 and sys.argv[1] == "set":
        set_status(sys.argv[2], sys.argv[3])
    else:
        print(__doc__)
