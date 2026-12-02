"""Bounded JSON requests to fixed integration hosts."""

import http.client
import json
import ssl


class IntegrationError(Exception):
    """An integration failure suitable for terminal output."""


def request_json(host, path, *, token=None, headers=None, payload=None):
    """Make one HTTPS request without following redirects or retrying writes."""
    try:
        import truststore
    except ImportError as exc:
        raise IntegrationError("Install requirements-integrations.txt first.") from exc
    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    connection = http.client.HTTPSConnection(host, timeout=20, context=context)
    request_headers = {"Accept": "application/json", "User-Agent": "LEO-desktop", **(headers or {})}
    if token:
        request_headers["Authorization"] = f"Bearer {token}"
    if payload is not None:
        request_headers["Content-Type"] = "application/json"
    try:
        connection.request(
            "GET" if payload is None else "POST", path,
            body=None if payload is None else json.dumps(payload), headers=request_headers,
        )
        with connection.getresponse() as response:
            if response.status != 200:
                if response.status == 401:
                    raise IntegrationError("Authorization expired or was revoked. Reconnect the account.")
                if response.status == 429 or response.getheader("X-RateLimit-Remaining") == "0":
                    raise IntegrationError("The service rate limit was reached. Try again later.")
                if response.status in (403, 404):
                    raise IntegrationError(f"Access denied or resource unavailable (HTTP {response.status}).")
                raise IntegrationError(f"The service returned HTTP {response.status}.")
            body = response.read(8 * 1024 * 1024 + 1)
            if len(body) > 8 * 1024 * 1024:
                raise IntegrationError("The service response exceeds LEO's size limit.")
            return json.loads(body)
    except (OSError, http.client.HTTPException) as exc:
        raise IntegrationError("Could not complete the HTTPS request. Check your connection.") from exc
    except ValueError as exc:
        raise IntegrationError("The service returned invalid JSON.") from exc
    finally:
        connection.close()


def terminal_text(value: str) -> str:
    """Remove terminal control characters from external text."""
    return "".join(char for char in value if char.isprintable() or char in "\n\t")
