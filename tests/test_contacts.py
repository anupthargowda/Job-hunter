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
