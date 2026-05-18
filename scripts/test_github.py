"""Test GitHub PAT access to all 5 TalentNet repos."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dotenv import load_dotenv
load_dotenv()

from github import Github

REPOS = [
    "TalentNet/ssr-community",
    "TalentNet/ssr-bench",
    "TalentNet/deadpool",
    "TalentNet/the-batman",
    "TalentNet/green-lantern",
]

g = Github(os.getenv("GITHUB_PAT"))
user = g.get_user()
print(f"Authenticated as: {user.login}\n")

for repo_name in REPOS:
    try:
        repo = g.get_repo(repo_name)
        lang = repo.language or "unknown"
        size = repo.size
        default_branch = repo.default_branch
        print(f"  OK  {repo_name}  [{lang}]  {size}KB  branch={default_branch}")
    except Exception as e:
        print(f"  FAIL {repo_name}: {e}")
