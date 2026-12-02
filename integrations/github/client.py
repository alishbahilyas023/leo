"""Read-only GitHub activity through the official REST API."""

import re
import webbrowser

from integrations.credentials import load
from integrations.http import IntegrationError, request_json, terminal_text


def github_get(path: str, *, token: str | None = None):
    """Fetch a GitHub resource from the fixed API origin."""
    return request_json(
        "api.github.com", path, token=token,
        headers={"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"},
    )


def repository_name(value: str) -> str:
    """Validate a repository before using it in a URL."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}", value):
        raise IntegrationError("Enter a GitHub repository as OWNER/REPO.")
    if value.split("/")[1] in {".", ".."}:
        raise IntegrationError("Enter a GitHub repository as OWNER/REPO.")
    return value


def handle_github(command: str) -> str:
    """Run one bounded repository, activity, or notifications query."""
    action, _, argument = command.strip().partition(" ")
    action = action.lower()
    argument = argument.strip()
    if not action:
        return ("GitHub commands: /github repos | notifications | commits OWNER/REPO | "
                "issues OWNER/REPO | pulls OWNER/REPO | report OWNER/REPO | open OWNER/REPO")
    if action == "open":
        url = f"https://github.com/{repository_name(argument)}"
        if not webbrowser.open(url, new=2):
            raise IntegrationError("Could not open the default browser.")
        return f"Sent {url} to the default browser."
    if action in {"repos", "notifications"} and not argument:
        credential = "github" if action == "repos" else "github-notifications"
        token = load(credential)
        if not token:
            raise IntegrationError(f"Connect first with python -m integrations.setup {credential}.")
        endpoint = "/user/repos?sort=updated&per_page=20" if action == "repos" else "/notifications?per_page=20"
        rows = _items(github_get(endpoint, token=token))
        if action == "repos":
            return _lines(row["full_name"] for row in rows)
        return _lines(f'{row["repository"]["full_name"]}: {row["subject"]["title"]}' for row in rows)
    if action not in {"commits", "issues", "pulls", "report"}:
        raise IntegrationError("Unknown GitHub command. Enter /github for help.")
    repo = repository_name(argument)
    token = load("github")
    sections = ("commits", "issues", "pulls") if action == "report" else (action,)
    output = []
    for section in sections:
        query = "per_page=10" if section == "commits" else "state=open&per_page=30"
        rows = _items(github_get(f"/repos/{repo}/{section}?{query}", token=token))
        if section == "issues":
            rows = [row for row in rows if "pull_request" not in row]
        if section == "commits":
            lines = (
                f'{row["sha"][:7]} {row["commit"]["message"].partition(chr(10))[0] or "(empty message)"}'
                for row in rows[:10]
            )
        else:
            lines = (f'#{row["number"]} {row["title"]}' for row in rows[:10])
        output.append(f"{section.title()}\n{_lines(lines)}")
    return f"{repo}\n" + "\n\n".join(output)


def _items(data):
    if not isinstance(data, list):
        raise IntegrationError("GitHub returned an unexpected response.")
    return data


def _lines(lines):
    return "\n".join(terminal_text(line)[:300] for line in lines) or "No items in the fetched results."
