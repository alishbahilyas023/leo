"""Explicit setup for GitHub and Gmail account credentials."""

import argparse
import getpass
import json
import re
import sys
import warnings
from pathlib import Path

from integrations.credentials import save
from integrations.github.client import github_get
from integrations.gmail.client import SCOPES, _TOKEN_URI
from integrations.http import IntegrationError


def main() -> int:
    """Prompt for a GitHub token or open Google's desktop consent flow."""
    parser = argparse.ArgumentParser(description="Connect a LEO integration.")
    parser.add_argument("service", choices=("github", "github-notifications", *SCOPES))
    parser.add_argument("client_json", type=Path, nargs="?")
    args = parser.parse_args()
    try:
        if args.service in {"github", "github-notifications"}:
            if args.client_json:
                parser.error("GitHub setup expects only the service name.")
            if not sys.stdin.isatty():
                raise IntegrationError("Run GitHub setup in an interactive terminal.")
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                try:
                    token = getpass.getpass("GitHub personal access token: ").strip()
                except getpass.GetPassWarning as exc:
                    raise IntegrationError("The terminal cannot hide token entry.") from exc
            if not re.fullmatch(r"[A-Za-z0-9_]{10,512}", token):
                raise IntegrationError("Enter a valid personal access token.")
            endpoint = "/user" if args.service == "github" else "/notifications?per_page=1"
            github_get(endpoint, token=token)
            save(args.service, token)
        else:
            if not args.client_json:
                parser.error("Gmail setup needs the path to the Desktop app OAuth client JSON.")
            _google(args.service, args.client_json)
    except (OSError, ValueError, KeyError, IntegrationError) as exc:
        print(f"LEO> {exc if isinstance(exc, IntegrationError) else 'Could not complete credential setup.'}", file=sys.stderr)
        return 1
    print(f"Connected {args.service}.")
    return 0


def _google(account: str, client_path: Path) -> None:
    try:
        import truststore

        truststore.inject_into_ssl()
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError as exc:
        raise IntegrationError("Install requirements-integrations.txt first.") from exc
    installed = json.loads(client_path.read_text(encoding="utf-8"))["installed"]
    config = {"installed": {
        "client_id": installed["client_id"], "client_secret": installed["client_secret"],
        "auth_uri": "https://accounts.google.com/o/oauth2/auth", "token_uri": _TOKEN_URI,
        "redirect_uris": ["http://localhost"],
    }}
    try:
        flow = InstalledAppFlow.from_client_config(config, scopes=SCOPES[account], autogenerate_code_verifier=True)
        credential = flow.run_local_server(
            host="127.0.0.1", port=0, timeout_seconds=180, prompt="consent select_account",
            authorization_prompt_message="Complete Google consent in the browser.",
        )
    except Exception as exc:
        raise IntegrationError("Google consent did not complete. Check the OAuth client and test-user settings.") from exc
    if not credential.refresh_token:
        raise IntegrationError("Google did not issue an offline credential. Reconnect and approve consent.")
    granted = credential.granted_scopes or credential.scopes
    if not set(SCOPES[account]).issubset(granted or ()):
        raise IntegrationError("The account did not grant all requested permissions.")
    save(account, credential.to_json(strip=["id_token"]))


if __name__ == "__main__":
    raise SystemExit(main())
