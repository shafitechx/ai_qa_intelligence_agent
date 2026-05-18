import os
from dotenv import load_dotenv
from atlassian import Jira

load_dotenv()
jira = Jira(url=os.getenv("JIRA_URL"), username=os.getenv("JIRA_EMAIL"), password=os.getenv("JIRA_API_TOKEN"), cloud=True)

results = jira.jql("issuetype in (Story, Task, Bug) AND project in (AD, AIP, AI) ORDER BY updated DESC", limit=8)
for i in results.get("issues", []):
    f = i["fields"]
    parent_key = f.get("parent", {}).get("key", "none") if f.get("parent") else "none"
    print(f"{i['key']} [{f['issuetype']['name']}] parent={parent_key} | {f['summary'][:55]}")
