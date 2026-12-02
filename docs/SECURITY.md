# Security and privacy

The Phase 1 client connects directly to loopback and checks for an installed GGUF model before starting the conversation. It rejects cloud-tagged model selections. Prompts and replies stay in session memory in the Python process while the session runs. Windows terminal scrollback and Ollama diagnostics are controlled by their respective applications.

Phase 1 requires zero API credentials and prints model replies as text.

Voice capture starts when the talk button is held or the user explicitly arms one wake session. Push-to-talk audio stays in process memory and is discarded after processing. Windows handles the wake grammar locally. Setup downloads the Whisper weights, and inference uses those local files. The transcript is passed to the existing local Ollama session.

Phase 3 accepts desktop actions from user input through the fixed Python registry. Model replies are displayed as text. Launch targets are fixed URLs and approved Windows executable locations. Search enumerates filenames under directories selected at startup, skipping symbolic links and Windows reparse points. Screenshots require a typed confirmation and use a new local filename for every capture.

The local audit log records UTC time, action name and outcome. Search terms, filenames, screenshots, system readings and chat text stay out of that log.

Phase 4 keeps the SQLite database and its backups in Windows Local AppData, outside the project folder. SQLite files are readable by accounts or programs with filesystem access to them. Save only information appropriate for that storage. Deleting a record from the current database leaves copies in earlier backups. Saved conversations are available through typed inspection commands. `/memory ask` sends matching saved preferences to local Ollama when explicitly requested.

Phase 5 stores OAuth credentials and GitHub tokens in Windows Credential Manager. API calls use fixed HTTPS hosts with certificate verification. Email bodies are supplied to local Ollama only when explicitly summarizing or drafting, without adding them to chat history. The model produces text. Gmail sends require a typed confirmation of the exact From, To, subject, and body, plus a matching verified sending identity. Local drafts expire when LEO exits.
