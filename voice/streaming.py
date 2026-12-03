"""Split streamed English replies into speakable sentence segments."""

import re

_END = re.compile(r'[.!?]+["\')\]]*(?=\s)')
_ABBREVIATION = re.compile(r"\b(?:Mr|Mrs|Ms|Dr|Prof|vs|e\.g|i\.e|[A-Z])\.$")
_FINAL = re.compile(r'[.!?]+["\')\]]*$')


class Sentences:
    """Buffer token fragments until a sentence boundary arrives."""

    def __init__(self):
        self.buffer = ""

    def add(self, token):
        self.buffer += token
        sentences = []
        start = 0
        for match in _END.finditer(self.buffer):
            part = self.buffer[start:match.end()].strip()
            if part and not _ABBREVIATION.search(part) and not re.fullmatch(r"\d+\.", part):
                sentences.append(part)
                start = match.end()
        self.buffer = self.buffer[start:].lstrip()
        return sentences

    def finish(self):
        remainder, self.buffer = self.buffer.strip(), ""
        return remainder

    @staticmethod
    def complete(text):
        """Check for final punctuation when the stream closes."""
        return bool(_FINAL.search(text))
