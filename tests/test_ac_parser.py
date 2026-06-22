"""
Unit tests for app/integrations/jira/ac_parser.py

The AC parser handles two real Jira description formats (AIP numbered, BT inline
Given/When/Then) plus Unleash flag extraction. It has broken several times during
development on section-boundary and blank-line edge cases, so these tests lock in
the confirmed-working behavior.
"""
from app.integrations.jira.ac_parser import parse_ticket_description


# ── AIP numbered format ───────────────────────────────────────────────────────

def test_aip_numbered_two_acs():
    desc = (
        "**User Story**\nAs a user\n\n"
        "**Acceptance Criteria**\n\n"
        "**AC 1 - Summary note is created**\n\n"
        "Given a session\nWhen it ends\nThen popup appears\n\n"
        "**AC 2 - Note displays icon**\n\n"
        "Given note exists\nWhen user views\nThen icon shown\n\n"
        "**Unleash Flag/Feature**\n"
        "| Unleash Flag Name | aiInterviewAssistant |\n\n"
        "**Application Impacted**\nBench\n"
    )
    result = parse_ticket_description(desc)
    acs = result["acceptance_criteria"]
    assert [a["id"] for a in acs] == ["AC 1", "AC 2"]
    assert acs[0]["title"] == "Summary note is created"
    assert "popup appears" in acs[0]["text"]
    assert result["unleash_flags"] == ["aiInterviewAssistant"]


def test_aip_unicode_dash_separator():
    """Title separator may be en-dash, em-dash, or hyphen."""
    desc = (
        "**Acceptance Criteria**\n\n"
        "**AC 1 – En dash title**\nGiven x\nThen y\n\n"
        "**AC 2 — Em dash title**\nGiven a\nThen b\n\n"
        "**Application Impacted**\nBench\n"
    )
    acs = parse_ticket_description(desc)["acceptance_criteria"]
    assert [a["id"] for a in acs] == ["AC 1", "AC 2"]
    assert acs[0]["title"] == "En dash title"
    assert acs[1]["title"] == "Em dash title"


def test_aip_preserves_number_gaps():
    """If a ticket numbers AC 1 then AC 3, the parser keeps the real numbers."""
    desc = (
        "**Acceptance Criteria**\n\n"
        "**AC 1 - First**\nGiven x\n\n"
        "**AC 3 - Third**\nGiven y\n\n"
        "**Something Else**\ntext\n"
    )
    acs = parse_ticket_description(desc)["acceptance_criteria"]
    assert [a["id"] for a in acs] == ["AC 1", "AC 3"]


# ── BT inline Given/When/Then format ──────────────────────────────────────────

def test_bt_inline_blocks():
    desc = (
        "**Acceptance Criteria**\n"
        "Given candidates with assignments\nWhen I view them\nThen a badge shows\n\n"
        "Given count is 0\nWhen rendered\nThen no badge\n\n"
        "**Unleash Flag/Feature**\n"
        "| Unleash Flag Name | knownContractorBadging |\n"
        "| Batman Feature Name | N/A |\n"
    )
    result = parse_ticket_description(desc)
    acs = result["acceptance_criteria"]
    assert [a["id"] for a in acs] == ["AC 1", "AC 2"]
    assert acs[0]["text"].startswith("Given candidates")
    assert "badge shows" in acs[0]["text"]
    assert result["unleash_flags"] == ["knownContractorBadging"]


def test_bt_underscore_given_marker():
    """BT tickets sometimes use _Given_ italic markers."""
    desc = (
        "**Acceptance Criteria**\n"
        "_Given_ a recruiter searches\n_When_ results load\n_Then_ icon shows\n\n"
        "**Application Impacted**\nBench\n"
    )
    acs = parse_ticket_description(desc)["acceptance_criteria"]
    assert len(acs) == 1
    assert acs[0]["id"] == "AC 1"


# ── Unleash flag extraction ───────────────────────────────────────────────────

def test_flag_with_backticks():
    desc = (
        "**Acceptance Criteria**\nGiven x\nThen y\n\n"
        "**Unleash Flag/Feature**\n"
        "| Unleash Flag Name | `customFormsV2` |\n"
    )
    assert parse_ticket_description(desc)["unleash_flags"] == ["customFormsV2"]


def test_flag_placeholders_skipped():
    """Placeholder values (Yes/No/N/A/TBD) are not real flag names."""
    for placeholder in ["Yes", "No", "N/A", "TBD", ""]:
        desc = (
            "**Acceptance Criteria**\nGiven x\nThen y\n\n"
            f"**Unleash Flag/Feature**\n| Unleash Flag Name | {placeholder} |\n"
        )
        assert parse_ticket_description(desc)["unleash_flags"] == []


def test_no_flag_section():
    desc = "**Acceptance Criteria**\nGiven x\nThen y\n\n**Application Impacted**\nBench\n"
    assert parse_ticket_description(desc)["unleash_flags"] == []


# ── Edge cases that broke during development ──────────────────────────────────

def test_empty_description():
    result = parse_ticket_description("")
    assert result["acceptance_criteria"] == []
    assert result["unleash_flags"] == []


def test_no_acceptance_criteria_section():
    desc = "**User Story**\nAs a user I want a thing\n\n**Application Impacted**\nBench\n"
    assert parse_ticket_description(desc)["acceptance_criteria"] == []


def test_ac_section_is_last_section():
    """No trailing section after AC — must still parse to end of description."""
    desc = (
        "**User Story**\nAs a user\n\n"
        "**Acceptance Criteria**\n\n"
        "**AC 1 - Only criterion**\nGiven x\nWhen y\nThen z"
    )
    acs = parse_ticket_description(desc)["acceptance_criteria"]
    assert len(acs) == 1
    assert acs[0]["title"] == "Only criterion"
    assert "Then z" in acs[0]["text"]


def test_freeform_ac_fallback():
    """AC text with no AC-N markers and no Given blocks → single fallback AC."""
    desc = (
        "**Acceptance Criteria**\n"
        "The page must load in under 2 seconds and show all results.\n\n"
        "**Application Impacted**\nBench\n"
    )
    acs = parse_ticket_description(desc)["acceptance_criteria"]
    assert len(acs) == 1
    assert acs[0]["id"] == "AC 1"
    assert "2 seconds" in acs[0]["text"]


def test_blank_lines_between_ac_and_next_section():
    """Blank lines must not cause the AC section to capture the next heading."""
    desc = (
        "**Acceptance Criteria**\n\n"
        "**AC 1 - First**\nGiven x\nThen y\n\n\n\n"
        "**UX Solution**\nSome design notes here\n"
    )
    acs = parse_ticket_description(desc)["acceptance_criteria"]
    assert len(acs) == 1
    assert "UX Solution" not in acs[0]["text"]
    assert "design notes" not in acs[0]["text"]


def test_real_bt_ticket_shape():
    """Mirrors the real BT-9580 structure from the live audit."""
    desc = (
        "**User Story**\nAs a recruiter I want a badge\n\n"
        "**Acceptance Criteria**\n"
        "Given candidates with one or more completed assignments in the current tenant\n"
        "When I view them in the job card with the flag enabled\n"
        "Then a numeric badge displays the count\n\n"
        "* No badge renders when the count is 0\n"
        "* Behavior is gated by the flag\n\n"
        "**UX Solution**\nUX Notes here\n\n"
        "**Unleash Flag/Feature**\n"
        "| Unleash Flag Name | knownContractorBadging |\n"
        "| Batman Feature Name | N/A |\n"
    )
    result = parse_ticket_description(desc)
    assert len(result["acceptance_criteria"]) >= 1
    assert result["unleash_flags"] == ["knownContractorBadging"]
    # AC text must not bleed into the UX Solution section
    assert "UX Notes" not in result["acceptance_criteria"][0]["text"]
