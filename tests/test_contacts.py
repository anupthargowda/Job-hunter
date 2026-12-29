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
