"""Typed controls for inspecting and approving persistent memory."""

from collections.abc import Callable

from core.assistant import Assistant
from memory.database import MemoryStoreError
from memory.memory_manager import Memory, preference_name

HELP = """Memory commands
  /memory set NAME = VALUE     Save or update a preference
  /memory list                 Show saved preferences
  /memory forget NAME          Delete one preference
  /memory ask QUESTION         Ask using matching saved preferences
  /memory save-chat             Save the latest successful chat exchange
  /memory chats [BEFORE_ID]     Show ten saved exchanges
  /memory forget-chat ID        Delete one saved exchange
  /memory tasks                 Show recent desktop outcomes
  /memory backup                Copy the current local database"""


def handle_memory(
    text: str, memory: Memory, assistant: Assistant, confirm: Callable[[str], bool]
) -> str:
    """Execute a typed memory command with confirmation for writes and exports."""
    command = text.split(maxsplit=2)
    if len(command) == 1:
        return HELP
    action = command[1].lower()
    argument = command[2].strip() if len(command) == 3 else ""
    if action == "set":
        name, separator, value = argument.partition("=")
        if not separator or not value.strip():
            raise MemoryStoreError("Use /memory set NAME = VALUE.")
        name = preference_name(name)
        if not confirm(f'Save or update "{name}" locally? Keep credentials out of memory.'):
            return "Action canceled."
        memory.save_preference(name, value)
        return f'Saved preference "{name}".'
    if action == "list" and not argument:
        return "\n".join(f"{name} = {value}" for name, value in memory.preferences()) or "No saved preferences."
    if action == "forget":
        name = preference_name(argument)
        if not confirm(f'Delete saved preference "{name}"?'):
            return "Action canceled."
        return "Preference deleted." if memory.forget_preference(name) else "Preference not found."
    if action == "ask" and argument:
        return assistant.ask(argument, preferences=memory.relevant(argument))
    if action == "save-chat" and not argument:
        if not assistant.history:
            return "There is no completed chat exchange to save."
        question, answer = (message["content"] for message in list(assistant.history)[-2:])
        if len(question) > 4_000 or len(answer) > 4_000:
            raise MemoryStoreError("Each saved message must be at most 4,000 characters.")
        if not confirm("Save the latest question and answer locally? Keep credentials out of memory."):
            return "Action canceled."
        return "Chat exchange saved." if memory.save_turn(question, answer) else "That exchange is already saved."
    if action == "chats":
        turns = memory.conversations(_turn_id(argument) if argument else 0)
        return "\n".join(
            f"#{turn_id}\nYou: {_display(question)}\nLEO: {_display(answer)}"
            for turn_id, question, answer in turns
        ) or "No saved chat exchanges on this page."
    if action == "forget-chat":
        turn_id = _turn_id(argument)
        if not confirm(f"Delete saved exchange #{turn_id}?"):
            return "Action canceled."
        return "Chat exchange deleted." if memory.forget_conversation(turn_id) else "Chat exchange not found."
    if action == "tasks" and not argument:
        return "\n".join(
            f"{when}  {name}  {outcome}" for when, name, outcome in memory.tasks()
        ) or "No desktop tasks recorded in memory."
    if action == "backup" and not argument:
        if not confirm("Create a local copy of all saved memory?"):
            return "Action canceled."
        return f"Backup saved to {memory.database.backup()}."
    raise MemoryStoreError("Unknown memory command. Enter /memory for help.")


def _turn_id(text: str) -> int:
    if len(text) > 18 or not text.isascii() or not text.isdecimal() or int(text) == 0:
        raise MemoryStoreError("Enter a positive chat ID from /memory chats.")
    return int(text)


def _display(text: str) -> str:
    return "".join(char for char in text if char.isprintable() or char in "\n\t")
