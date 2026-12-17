"""Define desktop tools with their input schema and permission requirements."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from tools.app_launcher import open_application, open_project_folder
from tools.browser import open_linkedin_job, open_linkedin_jobs, open_linkedin_people, open_website, open_youtube_video
from tools.file_manager import search_files
from tools.screenshot import take_screenshot
from tools.system_info import system_info

HELP = (
    'Desktop commands\n'
    '  Open VS Code, Notepad, File Explorer, GitHub, LinkedIn or YouTube\n'
    '  Open Task Manager or Paint\n'
    '  Open my project folder\n'
    '  Open Chrome, search Google for TOPIC, open a new tab or switch to tab NUMBER\n'
    '  Search YouTube for TITLE, play the first video, pause YouTube or set YouTube volume to 30\n'
    '  Create a folder named NAME or open PROJECT in VS Code (select a local folder first)\n'
    '  Play TITLE on YouTube or play YOUTUBE_VIDEO_LINK\n'
    '  Search LinkedIn jobs for ROLE or open LinkedIn job ID\n'
    '  Search LinkedIn people for CEO in INDUSTRY and review a connection note\n'
    '  Search for README.md (start LEO with --search-root PATH)\n'
    '  Check my battery percentage, available storage or system health\n'
    '  Show me running apps\n'
    '  Take a screenshot (confirmation required)'
)


@dataclass(frozen=True)
class Tool:
    """A named registry entry with a description, input schema and handler."""

    description: str
    handler: Callable[..., str]
    takes_argument: bool = False
    confirmation: str | None = None
    parameters: tuple[str, ...] | None = None
    remote: bool = False


def build_registry(roots: tuple[Path, ...]) -> dict[str, Tool]:
    """Build the fixed registry for one session's approved search roots."""
    return {
        "help": Tool("List supported commands", lambda _: HELP),
        "application": Tool("Open an approved application", open_application, True),
        "website": Tool("Open an approved website", open_website, True),
        "youtube_video": Tool("Open a YouTube video or title search", open_youtube_video, True),
        "linkedin_jobs": Tool("Search for jobs on LinkedIn", open_linkedin_jobs, True),
        "linkedin_job": Tool("Open a LinkedIn job listing", open_linkedin_job, True),
        "linkedin_people": Tool("Open LinkedIn People results and draft a connection note", open_linkedin_people, True),
        "project_folder": Tool("Open the LEO project folder", lambda _: open_project_folder()),
        "file_search": Tool("Search for a filename", lambda query: search_files(query, roots), True),
        "system_info": Tool("Read an approved system metric", system_info, True),
        "screenshot": Tool(
            "Save a primary-screen PNG", lambda _: take_screenshot(),
            confirmation="Capture the primary display and save it under data/screenshots?",
        ),
    }
