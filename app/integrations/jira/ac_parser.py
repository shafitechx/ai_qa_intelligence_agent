"""
Parses Acceptance Criteria and Unleash feature flags from a Jira ticket description.

Supports two formats found in the live Jira instance:

  AIP format (numbered):
    **AC 1 – Title of acceptance criterion**
    Given ...
    When ...
    Then ...

  BT format (unnumbered Given/When/Then blocks):
    **Acceptance Criteria**
    _Given_ a user does something
    _When_ an action occurs
    _Then_ the result is expected
"""
import re

# ── Helpers ───────────────────────────────────────────────────────────────────

def _extract_section(description: str, heading: str) -> str:
    """Return the text block that follows **Heading** until the next top-level **Section**."""
    heading_re = re.compile(rf'\*\*{re.escape(heading)}\*\*', re.IGNORECASE)
    m = heading_re.search(description)
    if not m:
        return ""
    # Start content after the heading's line
    start = description.find('\n', m.end())
    if start == -1:
        return ""
    start += 1
    # Find next top-level bold heading — NOT an AC sub-heading (AC N –)
    # Top-level headings look like: \n**Word ...** (capital, not "AC N")
    next_re = re.compile(r'\n\*\*(?!AC\s*\d)[A-Z][^\n]*\*\*', re.IGNORECASE)
    m2 = next_re.search(description, start)
    end = m2.start() if m2 else len(description)
    return description[start:end].strip()


# ── Public API ────────────────────────────────────────────────────────────────

def parse_ticket_description(description: str) -> dict:
    """
    Returns:
        {
            "acceptance_criteria": [
                {"id": "AC 1", "title": "...", "text": "Given...When...Then..."},
                ...
            ],
            "unleash_flags": ["flagName1", "flagName2"]
        }
    """
    return {
        "acceptance_criteria": _parse_acceptance_criteria(description),
        "unleash_flags":       _parse_unleash_flags(description),
    }


def _parse_acceptance_criteria(description: str) -> list[dict]:
    ac_section = _extract_section(description, "Acceptance Criteria")
    if not ac_section:
        return []

    # ── AIP format: **AC N – Title** ─────────────────────────────────────────
    numbered = re.compile(r'\*\*AC\s*(\d+)\s*[–—\-]\s*(.*?)\*\*', re.IGNORECASE)
    matches  = list(numbered.finditer(ac_section))
    if matches:
        results = []
        for i, m in enumerate(matches):
            ac_id = f"AC {m.group(1)}"
            title = m.group(2).strip()
            start = m.end()
            end   = matches[i + 1].start() if i + 1 < len(matches) else len(ac_section)
            text  = ac_section[start:end].strip()
            results.append({"id": ac_id, "title": title, "text": text})
        return results

    # ── BT format: split on _Given_ / Given blocks ────────────────────────────
    given_re = re.compile(
        r'(?:^|\n)[ \t]*(?:_Given_|Given )(.+?)(?=\n[ \t]*(?:_Given_|Given )|\Z)',
        re.DOTALL | re.IGNORECASE,
    )
    given_matches = list(given_re.finditer(ac_section))
    if given_matches:
        results = []
        for i, m in enumerate(given_matches):
            block      = ("Given " + m.group(1).strip()).strip()
            first_line = block.split('\n')[0][:100]
            results.append({
                "id":    f"AC {i + 1}",
                "title": first_line,
                "text":  block,
            })
        return results

    # ── Fallback: entire section as one AC ────────────────────────────────────
    if ac_section.strip():
        return [{"id": "AC 1", "title": "Acceptance Criteria", "text": ac_section}]
    return []


def _parse_unleash_flags(description: str) -> list[str]:
    """Extract flag names from the | Unleash Flag Name | flagName | table row."""
    flags   = []
    pattern = re.compile(
        r'\|\s*Unleash Flag Name\s*\|\s*`?([^|`\n]+?)`?\s*\|',
        re.IGNORECASE,
    )
    _skip = {'', 'n/a', 'tbd', 'yes', 'no', 'unleash flag name'}
    for m in pattern.finditer(description):
        flag = m.group(1).strip()
        if flag.lower() not in _skip:
            flags.append(flag)
    return flags
