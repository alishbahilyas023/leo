"""Isolated PDF text reader launched by the local workspace."""

import json
import sys
from io import BytesIO

MAX_PDF_PAGES = 100


class PdfIssue(Exception):
    pass


def extract(raw):
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(raw))
    if reader.is_encrypted:
        raise PdfIssue("Remove the PDF password with your document editor before attaching it.")
    if len(reader.pages) > MAX_PDF_PAGES:
        raise PdfIssue("PDF files must be at most 100 pages.")
    pages, length = [], 0
    for number, page in enumerate(reader.pages, 1):
        content = page.get_contents()
        if content is not None and len(content.get_data()) > 4 * 1024 * 1024:
            raise PdfIssue("This PDF has a complex page. Attach an exported text excerpt.")
        text = page.extract_text() or ""
        length += len(text)
        if length > 400_000:
            raise PdfIssue("This PDF has too much text. Attach a shorter excerpt.")
        pages.append((f"page {number}", text))
    return pages


if __name__ == "__main__":
    try:
        raw = sys.stdin.buffer.read(8 * 1024 * 1024 + 1)
        result = {"pages": extract(raw)}
    except ImportError:
        result = {"error": "Install requirements-gui.txt to read PDF files."}
    except PdfIssue as exc:
        result = {"error": str(exc)}
    except Exception:
        result = {"error": "This PDF could not be read."}
    print(json.dumps(result))
