"""Open fixed websites in the system browser."""

import webbrowser

from security.permissions import ToolError

WEBSITES = {
    "github": "https://github.com/",
    "linkedin": "https://www.linkedin.com/",
    "youtube": "https://www.youtube.com/",
}


def open_website(name: str) -> str:
    """Send an approved URL to the default browser."""
    url = WEBSITES.get(name)
    if url is None:
        raise ToolError(f"Website is outside the approved list: {name}.")
    if not webbrowser.open(url, new=2):
        raise ToolError(f"Windows could not open the default browser for {name}.")
    return f"Sent {name} to the default browser."
