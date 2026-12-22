"""Small helpers to look at or change the Jobs sheet from a chat, without a laptop.

  python -m scout.sheet_tools list                     print every job with its links
  python -m scout.sheet_tools set "Sortly" "Applied"   set Status on every row whose
                                                       company or title contains the text
"""
import sys

from scout.store import STATUSES, open_store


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


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "list":
        list_jobs()
    elif len(sys.argv) >= 4 and sys.argv[1] == "set":
        set_status(sys.argv[2], sys.argv[3])
    else:
        print(__doc__)
