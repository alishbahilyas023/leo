"""Permission and output boundaries for local desktop tools."""

import stat
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]


class ToolError(Exception):
    """A desktop action failure that can be shown to the user."""


def is_link_or_reparse(metadata) -> bool:
    """Identify symlinks, junctions and other Windows reparse points."""
    return stat.S_ISLNK(metadata.st_mode) or bool(
        getattr(metadata, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def output_directory(*parts: str) -> Path:
    """Create a project output directory while excluding redirected paths."""
    path = PROJECT
    for part in parts:
        path /= part
        path.mkdir(exist_ok=True)
        if is_link_or_reparse(path.lstat()):
            raise ToolError("LEO output folders must be regular project directories.")
    return path
