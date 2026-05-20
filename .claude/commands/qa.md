Run the full QA Intelligence pipeline for a Jira ticket.

Extract the ticket ID from `$ARGUMENTS` — works with any Jira project key format:
- `BT-8759`
- `BLT-0001`
- `NLTS-001`
- `#QA ticket: BT-8759`
- `ticket: NLTS-001`

The regex `[A-Z][A-Z0-9]+-\d+` dynamically matches any project key regardless of prefix length.

Then execute in the project root:

```bash
python run_qa.py $ARGUMENTS
```

Report back the terminal output clearly. If there are errors (missing API key, Qdrant down, Jira auth failure), explain what is wrong and what the user needs to do to fix it.
