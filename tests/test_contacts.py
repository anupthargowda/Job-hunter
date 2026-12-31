from scout import contacts


def test_role_of():
    assert contacts.role_of("Co-Founder & CEO") == "CEO / founder"
    assert contacts.role_of("Senior Technical Recruiter") == "Recruiter"
    assert contacts.role_of("Director of Product Management") == "Hiring manager"
    assert contacts.role_of("Software Engineer") == ""


def test_contacts_without_search_give_linkedin_searches():
    row = {"Company": "Acme", "Job description (for agents)": "Questions? Email jobs@acme.com"}
    out = contacts.contacts_for(row, key="")
    assert out["CEO / founder"].startswith("Not found. Search: https://www.linkedin.com/")
    assert "jobs@acme.com" in out["Recruiter"]


def test_best_apply_link_prefers_company_site():
    from scout.sources.google_jobs import best_apply_link, is_aggregator
    opts = [{"link": "https://www.iimjobs.com/j/1"}, {"link": "https://in.linkedin.com/jobs/1"},
            {"link": "https://jobs.lever.co/acme/1"}]
    assert best_apply_link(opts) == "https://jobs.lever.co/acme/1"
    assert best_apply_link(opts[:2]) == "https://in.linkedin.com/jobs/1"
    assert is_aggregator("https://www.iimjobs.com/j/1")


def test_agency_ats_link_kept():
    from scout.sources.google_jobs import is_aggregator
    assert not is_aggregator("https://jobs.lever.co/jobgether/123/apply")
    assert is_aggregator("https://jobgether.com/offer/123")


def test_people_from_sheet():
    from scout.outreach import people_from_sheet
    row = {"Hiring manager": "Asha Rao – Director of Product\nhttps://in.linkedin.com/in/asha",
           "CEO / founder": "Not found. Search: https://x", "Recruiter": "Ravi K – Talent Partner\nravi@acme.com"}
    ppl = people_from_sheet(row)
    assert [p["name"] for p in ppl] == ["Asha Rao", "Ravi K"]
    assert ppl[0]["linkedin"].endswith("/asha") and ppl[1]["email"] == "ravi@acme.com"


def test_fake_handle_names_rejected():
    from scout.outreach import real_name
    assert not real_name("SaphirePuma Wuat")
    assert real_name("Richie Khandelwal") and real_name("John McDonald")


def test_connection_note_titles_clean():
    from scout.outreach import connection_note
    n = connection_note("Mike", "Computacenter - Product Manager - Automation & Artificial Intelligence", "Computacenter", "x")
    assert "Computacenter - Product" not in n and len(n) <= 200 and "Automation  " not in n
    n = connection_note("", "Senior Product Manager (f/m/d)", "1074 Amgen Technology Pvt Ltd.", "x")
    assert "(f/m/d)" not in n and "Ltd.." not in n and "1074" not in n
