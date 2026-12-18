# PSX Reporting Agent

A local Pakistan Stock Exchange reporting agent. Phase 1 establishes configuration, SQLite storage, a FastAPI backend and local Qwen inference through Ollama. Market and news collection, trading, messaging and the dashboard belong to later phases.

## Requirements

- Windows and Python 3.11 or newer.
- Ollama installed and running locally.
- `qwen2.5:3b` (default) or `qwen2.5:1.5b` (smaller alternative) available in Ollama.

## Install on Windows

Open PowerShell in this project folder.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
ollama list
```

If Python is installed outside the Windows launcher, use `python -m venv .venv` instead. If the selected Qwen model is missing, run `ollama pull qwen2.5:3b` or `ollama pull qwen2.5:1.5b` as appropriate. A running Ollama desktop app normally starts the local server automatically. If it is stopped, run `ollama serve` in a separate terminal.

## Configuration

Edit `.env` in the project root. Existing process environment variables take precedence.

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_PATH` | `data/psx.db` | SQLite file, relative to the project root or absolute |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | HTTP address of the local Ollama service |
| `OLLAMA_MODEL` | `qwen2.5:3b` | Local, tagged Qwen model |
| `OLLAMA_CONNECT_TIMEOUT` | `5` | Connection timeout in seconds |
| `OLLAMA_READ_TIMEOUT` | `120` | Response timeout in seconds, including model generation |
| `LOG_LEVEL` | `INFO` | Application log verbosity |

Use `OLLAMA_MODEL=qwen2.5:1.5b` to switch to the smaller model. Restart the backend after configuration changes. No API keys are required.

## Run the backend

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The database and its tables are created automatically on startup. Open [API documentation](http://127.0.0.1:8000/docs) to try the endpoints interactively.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/health` | Check the backend and SQLite connection |
| GET | `/health/ollama` | Check Ollama and availability of the configured Qwen model |
| POST | `/api/test-llm` | Generate a short response from Qwen using a JSON prompt |

PowerShell examples:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/health/ollama
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/test-llm `
    -ContentType 'application/json' -Body '{"prompt":"Reply with a short greeting."}'
```

The prompt must contain 1–4,000 characters after trimming. The test endpoint limits generation to 256 tokens. Ollama connection or model availability failures return HTTP 503, timeouts return 504, and invalid upstream responses return 502. A cold model load may take longer than a subsequent generation. Increase the configured read timeout if needed.

The Ollama client uses the native [model list](https://docs.ollama.com/api/tags) and [generate](https://docs.ollama.com/api/generate) endpoints.

## Project structure

```text
app/
  api/routes.py           HTTP endpoints and error mapping
  services/ollama.py      Local Qwen client
  config.py               Environment settings and logging
  database.py             SQLite engine, sessions and schema startup
  models.py               SQLAlchemy models
  main.py                 FastAPI application entry point
tests/                    Database, Ollama client and API tests
.env.example              Example environment configuration
requirements.txt          Python dependencies
```

The initial database contains `companies`, `stock_prices` (daily OHLCV per company), `news_articles` and `reports`. News and reports may refer to an individual company or cover the market generally. Stock prices use PKR and timestamps should be supplied in UTC (stored without timezone offsets). The database layer exposes a SQLAlchemy session factory for future collectors and reporting services. Schema changes in later phases should use migrations.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Tests use temporary SQLite files and simulated Ollama HTTP responses to exercise persistence, constraints, configuration, generation, error handling and HTTP routes. The three API examples above provide a separate live smoke test with the installed Qwen model.
