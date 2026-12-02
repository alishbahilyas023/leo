"""Search filenames under directories explicitly selected for this session."""

import stat
from pathlib import Path

from security.permissions import ToolError, is_link_or_reparse

MAX_ENTRIES = 5_000
MAX_RESULTS = 20


def search_files(query: str, roots: tuple[Path, ...]) -> str:
    """Return bounded filename matches without opening files or following links."""
    if not query or len(query) > 120 or any(char in query for char in '/\\:'):
        raise ToolError("Enter a filename or part of a filename, up to 120 characters.")
    if not roots:
        raise ToolError("Start LEO with --search-root PATH to select a folder for file searches.")
    results: list[Path] = []
    pending = list(roots)
    visited = 0
    skipped = False
    needle = query.casefold()
    while pending:
        directory = pending.pop()
        try:
            if is_link_or_reparse(directory.lstat()) or directory.resolve() != directory:
                skipped = True
                continue
            for entry in directory.iterdir():
                if visited >= MAX_ENTRIES or len(results) >= MAX_RESULTS:
                    return _results(results, "Search limit reached. Try a narrower folder.")
                visited += 1
                try:
                    metadata = entry.lstat()
                except OSError:
                    skipped = True
                    continue
                if is_link_or_reparse(metadata):
                    continue
                if stat.S_ISDIR(metadata.st_mode):
                    pending.append(entry)
                elif stat.S_ISREG(metadata.st_mode) and needle in entry.name.casefold():
                    results.append(entry)
        except (OSError, RuntimeError):
            skipped = True
    note = "Some folders or entries could not be inspected." if skipped else ""
    return _results(results, note)


def _results(paths: list[Path], note: str) -> str:
    text = "\n".join(str(path) for path in sorted(paths)) or "No matching filenames found."
    return f"{text}\n{note}" if note else text
