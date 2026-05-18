"""Test full ticket hierarchy retrieval using the production JiraClient."""
import asyncio, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv()

from app.integrations.jira.client import JiraClient

async def main():
    client = JiraClient()
    ticket_id = "AIP-419"   # Task with parent
    print(f"Fetching {ticket_id} with full hierarchy...\n")

    data = await client.get_ticket_with_hierarchy(ticket_id)

    print(f"ID           : {data['id']}")
    print(f"Title        : {data['title']}")
    print(f"Type         : {data['issue_type']}")
    print(f"Status       : {data['status']}")
    print(f"Priority     : {data['priority']}")
    print(f"Labels       : {data['labels']}")
    print(f"Parent       : {data['parent']}")
    print(f"Epic         : {data['epic']}")
    print(f"Comments     : {len(data['comments'])}")
    print(f"\nAcceptance Criteria:\n{data['acceptance_criteria'][:400]}")
    print(f"\nRequirements:\n{data['requirements'][:300]}")
    print(f"\nRisks:\n{data['risks'][:200]}")
    print(f"\nRetrieval Query:\n{data['retrieval_query']}")

asyncio.run(main())
