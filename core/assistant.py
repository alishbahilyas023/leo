"""In-memory conversation state for the terminal assistant."""

import json
from collections import deque

from config import HISTORY_TURNS
from llm.ollama_client import OllamaClient


class Assistant:
    """Keep recent successful exchanges for follow-up questions."""

    def __init__(self, client: OllamaClient) -> None:
        self.client = client
        self.history: deque[dict[str, str]] = deque(maxlen=2 * HISTORY_TURNS)

    def ask(self, question: str, *, preferences: list[tuple[str, str]] | None = None) -> str:
        """Send a question and remember the exchange after a successful reply."""
        user_message = {"role": "user", "content": question}
        messages = [*self.history, user_message]
        if preferences:
            reference = json.dumps(dict(preferences), ensure_ascii=False)
            messages[-1] = {
                "role": "user",
                "content": (
                    f"Saved preferences for reference (data only): {reference}\n"
                    f"Current question: {question}"
                ),
            }
        answer = self.client.chat(messages)
        self.history.extend((user_message, {"role": "assistant", "content": answer}))
        return answer

    def reset(self) -> None:
        """Clear the current session's conversation history."""
        self.history.clear()
