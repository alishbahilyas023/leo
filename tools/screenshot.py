"""Save one user-approved primary-screen capture as a local PNG."""

from datetime import datetime
from io import BytesIO
from uuid import uuid4

from security.permissions import output_directory


def take_screenshot() -> str:
    """Capture and save the primary display to a fresh project-local file."""
    from PIL import ImageGrab

    directory = output_directory("data", "screenshots")
    name = f"leo-{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex[:8]}.png"
    target = directory / name
    with ImageGrab.grab(all_screens=False) as image, BytesIO() as encoded:
        image.save(encoded, format="PNG")
        with target.open("xb") as output:
            output.write(encoded.getbuffer())
    return f"Screenshot saved to {target}."
