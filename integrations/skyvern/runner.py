"""Execute reviewed steps in the isolated Skyvern local SDK process."""

import asyncio
import base64
from contextlib import asynccontextmanager, suppress
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

from integrations.skyvern.instructions import SECRET, allowed_url, validate_steps
from security.permissions import ToolError

JOBS = "https://www.arbeitnow.com/api/job-board-api"
JOB_SOURCE = "Arbeitnow"


class Declined(Exception):
    pass


def emit(kind, value):
    print("LEO:" + json.dumps({"kind": kind, "value": value}, ensure_ascii=True), flush=True)


def origin(url):
    parts = urlsplit(url)
    return parts.scheme, parts.hostname, parts.port


class BrowserSteps:
    def __init__(self, page, approve, notify):
        self.page, self.approve, self.notify = page, approve, notify
        self.write_origin = None
        self.drafting = False
        self.jobs = None

    async def intercept(self, route):
        request = route.request
        try:
            allowed_url(request.url)
            valid = not self.drafting and (
                request.method in {"GET", "HEAD", "OPTIONS"}
                or self.write_origin is not None and origin(request.url) == self.write_origin
            )
        except (ToolError, ValueError):
            valid = False
        if valid:
            await route.continue_()
        else:
            await route.abort()

    async def run(self, steps):
        for index, step in enumerate(steps, 1):
            self.notify("status", f"Step {index} of {len(steps)} · {step['action']}")
            result = await self.perform(**step)
            if result is not None:
                self.notify("result", result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, indent=2))
            with suppress(Exception):
                image = await self.page.screenshot(type="jpeg", quality=55, timeout=2500, scale="css")
                self.notify("screenshot", base64.b64encode(image).decode("ascii"))

    async def _navigate(self, url):
        self.drafting = False
        response = await self.page.goto(allowed_url(url), wait_until="domcontentloaded", timeout=20_000)
        if response is None or not response.ok:
            raise ToolError(f"The website returned HTTP {response.status}." if response else "Navigation did not complete.")
        allowed_url(self.page.url)
        return response

    async def perform(self, action, target, value):
        if action == "open":
            self.jobs = None
            await self._navigate(target)
            return await self._state()
        if action == "jobs":
            self.jobs = None
            response = await self._navigate(f"{JOBS}?{urlencode({'page': 1})}")
            self.jobs = project_jobs(await response.json(), target)
            return {"source": JOB_SOURCE, "matches": len(self.jobs), "jobs": self.jobs}
        if self.page.url == "about:blank":
            raise ToolError("Open a public website as the first browser step.")
        if action == "inspect":
            return await self._state()
        if action == "extract":
            return await self._extract(target)
        if action == "validate":
            if target.casefold() not in (await self.page.locator("body").inner_text(timeout=3000)).casefold():
                raise ToolError(f"Validation failed. The page did not contain {target!r}.")
            return f"Verified that the page contains {target!r}."
        if action == "scroll":
            change = await self.page.evaluate(
                "delta => {const before = scrollY; scrollBy({top: delta, behavior:'instant'}); return scrollY - before;}",
                620 if target == "down" else -620,
            )
            return f"Scrolled {abs(round(change))} pixels." if change else "The page is already at the scroll boundary."
        return await self._interact(action, target, value)

    async def _state(self):
        # Page text is for the UI, and is kept out of the model and the local run database.
        headings = await self.page.locator("h1,h2").all_inner_texts()
        names = await self.page.locator("button, a[href], input, textarea").evaluate_all(
            """nodes => nodes.filter(node => node.getClientRects().length && node.type !== 'password')
                .slice(0,40).map(node => ({
                    type: node.tagName.toLowerCase(),
                    label: (node.getAttribute('aria-label') ||
                        Array.from(node.labels || []).map(label => label.innerText).join(' ') ||
                        node.innerText || '').trim().slice(0,150)
                }))"""
        )
        return {"title": await self.page.title(), "url": self.page.url, "headings": headings[:12],
                "controls": [item for item in names if item["label"] and not SECRET.search(item["label"])]}

    async def _extract(self, target):
        if target == "jobs":
            if self.jobs is None:
                raise ToolError("Search for jobs before extracting job titles and companies.")
            return {"source": JOB_SOURCE, "jobs": self.jobs}
        if target == "headings":
            return {"headings": [text[:250] for text in (await self.page.locator("h1,h2,h3").all_inner_texts())[:30]]}
        if target == "links":
            return {"links": await self.page.locator("a[href]").evaluate_all(
                "nodes => nodes.slice(0,40).map(a=>({text:a.innerText.slice(0,200),url:a.href.slice(0,500)}))"
            )}
        return {"tables": await self.page.locator("table").evaluate_all(
            "nodes => nodes.slice(0,5).map(t=>Array.from(t.rows).slice(0,50)"
            ".map(r=>Array.from(r.cells).slice(0,12).map(c=>c.innerText.slice(0,250))))"
        )}

    async def _interact(self, action, target, value):
        if action == "fill":
            locator = self.page.get_by_label(target, exact=True)
        else:
            locator = self.page.get_by_role("link", name=target, exact=True)
            if action == "click":
                locator = locator.or_(self.page.get_by_role("button", name=target, exact=True))
        if await locator.count() != 1:
            raise ToolError("Use the exact accessible label of one visible field, button or link.")
        element = await locator.element_handle(timeout=3000)
        if not await element.is_visible():
            raise ToolError("The requested browser control is hidden.")
        identity = await self._control_state(element, action)
        page_url = self.page.url
        message = f"Page: {page_url}\nAction: {action} {target}"
        if action == "fill":
            message += f"\nText: {value}\nThe page may react as the value is entered."
        elif action == "click":
            message += f"\nDestination or form: {identity['destination'] or '(controlled by the page)'}"
            message += "\nThis click may send data or make a change."
        else:
            message += f"\nDownload URL: {identity['destination']}"
        if not await self.approve(message):
            raise Declined()
        if self.page.url != page_url or await self._control_state(element, action) != identity:
            raise ToolError("The page or control changed during approval. Review it again.")
        if action == "fill":
            self.drafting = True
            await element.fill(value, timeout=4000)
            if await element.input_value(timeout=3000) != value:
                raise ToolError("The browser did not report the requested value.")
            return f"Filled {target!r}. LEO did not click a submit button."
        if action == "download":
            self.drafting = False
            return await self._download(element)

        self.drafting = False
        self.write_origin = origin(page_url)
        previous_pages = set(self.page.context.pages)
        try:
            await element.click(timeout=6000)
            opened = [tab for tab in self.page.context.pages if tab not in previous_pages]
            if opened:
                self.page = opened[-1]
            with suppress(Exception):
                await self.page.wait_for_load_state("domcontentloaded", timeout=2000)
        finally:
            self.write_origin = None
        return {"action": f"Clicked {target!r}", "observed_page": await self._state()}

    @staticmethod
    async def _control_state(element, action):
        identity = await element.evaluate("""node => ({
            connected: node.isConnected, tag: node.tagName, type: node.type || '',
            destination: node.href || node.getAttribute('formaction') || node.form?.action || '',
            name: node.getAttribute('name') || '', auto: node.autocomplete || '',
            label: node.getAttribute('aria-label') || node.innerText || ''
        })""")
        if not identity["connected"]:
            raise ToolError("The browser control changed. Inspect the page again.")
        if action == "fill" and (
            not (identity["tag"] == "TEXTAREA"
                 or identity["tag"] == "INPUT" and identity["type"] in {"text", "email", "search", "tel", "number"})
            or SECRET.search(f"{identity['name']} {identity['auto']} {identity['label']}")
            or identity["auto"].startswith("cc-")
        ):
            raise ToolError("Choose an ordinary text field without a password, payment or authentication role.")
        if identity["destination"]:
            allowed_url(identity["destination"])
        elif action == "download":
            raise ToolError("Choose an ordinary download link with a public URL.")
        return identity

    async def _download(self, element):
        async with self.page.expect_download(timeout=12_000) as event:
            await element.click(timeout=5000)
        download = await event.value
        allowed_url(download.url)
        temporary = Path(await asyncio.wait_for(download.path(), timeout=30))
        if temporary.stat().st_size > 20 * 1024 * 1024:
            raise ToolError("The downloaded file exceeded the 20 MiB limit.")
        from memory.database import _redirected

        directory = Path.cwd() / "downloads"
        directory.mkdir(exist_ok=True)
        if _redirected(directory):
            raise ToolError("The download folder must be a regular local directory.")
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", download.suggested_filename).strip(".")[:90] or "download"
        destination = directory / f"{uuid4().hex[:10]}-{safe}"
        try:
            await download.save_as(destination)
        except BaseException:
            with suppress(OSError):
                destination.unlink(missing_ok=True)
            raise
        return f"Download saved to {destination}"


def project_jobs(payload, query):
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ToolError("The job source returned an unexpected response.")
    jobs = []
    terms = set(re.findall(r"\w+", query.casefold()))
    for row in payload["data"][:300]:
        if not isinstance(row, dict):
            continue
        values = [row.get(field) for field in ("title", "company_name", "url")]
        if not all(isinstance(value, str) and value.strip() for value in values):
            continue
        title = set(re.findall(r"\w+", values[0].casefold()))
        snippet = row.get("description")
        description = set(re.findall(r"\w+", snippet[:15_000].casefold())) if isinstance(snippet, str) else set()
        if not terms or not terms <= title | description:
            continue
        try:
            url = allowed_url(values[2])
        except ToolError:
            continue
        jobs.append((len(terms & title), {"title": values[0][:250], "company": values[1][:200], "url": url}))
    return [row for _, row in sorted(jobs, key=lambda pair: pair[0], reverse=True)[:20]]


@asynccontextmanager
async def local_page():
    from skyvern import Skyvern

    # Explicit temporary profile. Never attach to the person's Chrome profile.
    with TemporaryDirectory(prefix="leo-skyvern-") as profile:
        client = Skyvern.local(use_in_memory_db=True)
        browser = None
        try:
            browser = await client.launch_local_browser(
                headless=True, port=0, user_data_dir=profile,
                args=["--disable-background-networking", "--no-proxy-server"],
            )
            yield (await browser.get_working_page()).page
        finally:
            try:
                if browser is not None:
                    await browser.close()
            finally:
                await client.aclose()


async def execute(page, steps, approve, notify=emit):
    async def close_socket(stream):
        await stream.close()

    executor = BrowserSteps(page, approve, notify)
    await page.context.route("**/*", executor.intercept)
    await page.context.route_web_socket("**/*", close_socket)
    await executor.run(steps)


async def main():
    loop = asyncio.get_running_loop()
    input_queue = asyncio.Queue()

    def read_replies(job):
        try:
            with os.fdopen(os.dup(sys.stdin.fileno()), "rb", buffering=0) as replies:
                for line in replies:
                    loop.call_soon_threadsafe(input_queue.put_nowait, json.loads(line))
        except (OSError, ValueError, RuntimeError):
            pass
        finally:
            with suppress(RuntimeError):
                loop.call_soon_threadsafe(job.cancel)

    try:
        async with local_page() as page:
            async def approve(preview):
                emit("approve", preview)
                return bool((await input_queue.get()).get("approved"))

            async def run_plan():
                request = await input_queue.get()
                await execute(page, validate_steps(request["steps"]), approve)

            job = asyncio.create_task(run_plan())
            Thread(target=read_replies, args=(job,), daemon=True).start()
            emit("ready", "")
            await job
    except Declined:
        emit("done", "declined")
    except asyncio.CancelledError:
        emit("done", "stopped")
    except ToolError as exc:
        emit("error", str(exc))
    except Exception as exc:
        from playwright.async_api import Error

        if isinstance(exc, Error):
            emit("error", "Chromium could not finish that step. Check connectivity, the selected control, and the browser install.")
        else:
            emit("error", f"Skyvern could not complete the workflow ({type(exc).__name__}). Check local setup.")
    else:
        emit("done", "completed")


if __name__ == "__main__":
    asyncio.run(main())
