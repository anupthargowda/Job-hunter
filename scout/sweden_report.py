"""Every product job at the Swedish/Nordic companies, with what the filter says: python -m scout.sweden_report"""
import yaml

from .filters import eligibility, role_ok
from .main import load_companies
from .sources.company_boards import BOARD_READERS

SWEDISH = {"Truecaller", "Lovable", "Legora", "Kry", "Detectify", "Storytel", "Anyfin", "Hedvig", "Paradox Interactive", "Tibber",
           "Qliro", "Pinmeto", "Polestar", "H&M Group", "Carla", "Tracklib", "Brite Payments", "Neo4j", "Pleo"}
s = yaml.safe_load(open("config/settings.yaml"))
for c in load_companies():
    if c["name"] not in SWEDISH:
        continue
    try:
        jobs = BOARD_READERS[c["ats"]](c)
    except Exception as exc:
        print(f"ERR | {c['name']} | {exc}")
        continue
    for j in jobs:
        if "product" in j.title.lower() and any(w in j.title.lower() for w in ("manager", "owner", "lead", "head")):
            verdict, why = eligibility(j, s)
            print(f"SE | {c['name']} | {j.title} | {j.location} | {verdict} | {why[:90]} | {j.posted and j.posted.date()} | {j.url}")
