# Local API usage

LEO uses Ollama over HTTP on 127.0.0.1 port 11434.

| Method and path | Usage |
| --- | --- |
| `GET /api/tags` | Check that Ollama responds and lists the requested local GGUF model. |
| `POST /api/chat` | Send the model tag and role/content messages with streaming off. Read the final assistant message. |

The client reports unreachable services, missing models, timeouts, HTTP errors, and malformed replies. [Ollama model list](https://docs.ollama.com/api/tags) · [Ollama chat endpoint](https://docs.ollama.com/api/chat)
