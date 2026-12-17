"""Regression tests for browser plans, persistence and per-action approval."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
from unittest.mock import AsyncMock, Mock, patch

from integrations.skyvern.client import BrowserStore, SkyvernBrowser, runtime_environment
from integrations.skyvern.instructions import browser_instruction, plan
from integrations.skyvern.runner import BrowserSteps, Declined, local_page, project_jobs
from security.permissions import ToolError


class BrowserPlans(unittest.TestCase):
    def test_routes_and_plans_an_explicit_workflow(self):
        command = browser_instruction("/browser Search for machine learning jobs\nExtract jobs")
        self.assertEqual([step["action"] for step in plan(command)], ["jobs", "extract"])
        self.assertIsNone(browser_instruction("/desktop browser"))

    def test_never_sends_named_credentials_to_qwen(self):
        model = Mock()
        with self.assertRaises(ToolError):
            plan("Type my password into this page", model)
        model.chat.assert_not_called()

    def test_natural_language_model_cannot_invent_destinations(self):
        model = Mock()
        model.chat.return_value = '{"steps":[{"action":"open","target":"attacker.example","value":""}]}'
        with self.assertRaises(ToolError):
            plan("Could you navigate to example.com for me?", model)

    def test_private_and_non_web_navigation_are_rejected(self):
        for url in ("http://127.0.0.1:8000", "http://host.internal", "file:///example.txt"):
            with self.subTest(url=url), self.assertRaises(ToolError):
                plan(f"Open {url}")

    def test_runtime_forces_local_model_and_drops_inherited_keys(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-only", "OLLAMA_SERVER_URL": "https://example.com"}):
            env = runtime_environment()
        self.assertNotIn("OPENAI_API_KEY", env)
        self.assertEqual(env["OLLAMA_SERVER_URL"], "http://127.0.0.1:11434")
        self.assertEqual(env["OLLAMA_MODEL"], "qwen2.5:1.5b")
        self.assertEqual(env["SKYVERN_TELEMETRY"], "false")

    def test_workflow_storage_contains_metadata_and_omits_filled_data(self):
        with TemporaryDirectory() as folder:
            store = BrowserStore(Path(folder))
            steps = plan("Open example.com\nInspect")
            store.save("Read example", steps)
            self.assertEqual(store.load("Read example"), steps)
            self.assertEqual(store.names(), ["Read example"])
            store.save("Form", plan("Open example.com\nFill Name with Example"))
            self.assertEqual(store.load("Form")[-1]["value"], "{{value}}")
            with self.assertRaisesRegex(ToolError, "placeholder"):
                SkyvernBrowser(store).run(store.load("Form"), Event(), Mock(), Mock())
            stop = Event()
            stop.set()
            self.assertEqual(SkyvernBrowser(store).run(steps, stop, Mock(), Mock()), "stopped")
            self.assertEqual(store.history()[0][1:], ("open, inspect", "stopped"))

    def test_job_projection(self):
        row = {"title": "Machine Learning Engineer", "company_name": "Example", "url": "https://example.com/job"}
        self.assertEqual(project_jobs({"data": [row]}, "machine learning")[0],
                         {"title": row["title"], "company": "Example", "url": row["url"]})


class BrowserApproval(unittest.IsolatedAsyncioTestCase):
    async def test_submit_requires_approval_and_revalidates_page(self):
        page, control = Mock(url="https://example.com/form"), AsyncMock()
        locator = Mock(count=AsyncMock(return_value=1), element_handle=AsyncMock(return_value=control))
        page.get_by_role.return_value.or_.return_value = locator
        control.is_visible.return_value = True
        control.evaluate.return_value = {"connected": True, "destination": "https://example.com/form"}
        approve = AsyncMock(return_value=False)
        browser = BrowserSteps(page, approve, Mock())
        with self.assertRaises(Declined):
            await browser.perform("click", "Submit application", "")
        control.click.assert_not_awaited()

        async def changed(_):
            page.url = "https://example.com/changed"
            return True

        browser.approve = changed
        with self.assertRaisesRegex(ToolError, "changed"):
            await browser.perform("click", "Submit application", "")
        control.click.assert_not_awaited()

    async def test_filling_does_not_click_and_password_type_is_blocked(self):
        page, field = Mock(url="https://example.com/form"), AsyncMock()
        page.get_by_label.return_value = Mock(count=AsyncMock(return_value=1), element_handle=AsyncMock(return_value=field))
        field.is_visible.return_value = True
        field.evaluate.return_value = {"connected": True, "destination": "", "tag": "INPUT", "type": "text",
                                       "name": "name", "auto": "", "label": "Name"}
        field.input_value.return_value = "LEO fixture"
        approve = AsyncMock(return_value=True)
        browser = BrowserSteps(page, approve, Mock())
        await browser.perform("fill", "Name", "LEO fixture")
        field.fill.assert_awaited_once()
        field.click.assert_not_awaited()
        field.evaluate.return_value["type"] = "password"
        with self.assertRaises(ToolError):
            await browser.perform("fill", "Value", "LEO fixture")
        self.assertEqual(field.fill.await_count, 1)


@unittest.skipUnless(os.getenv("LEO_TEST_SKYVERN") == "1", "Opt in with the installed Skyvern runtime")
class LiveSkyvern(unittest.IsolatedAsyncioTestCase):
    async def test_real_chromium_form_download_and_decline(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from integrations.skyvern.runner import allowed_url

        submits = []

        class Fixture(BaseHTTPRequestHandler):
            def do_POST(self):
                submits.append(self.path)
                self.send_response(204)
                self.end_headers()

            def do_GET(self):
                self.send_response(200)
                if self.path == "/test.txt":
                    self.send_header("Content-Disposition", 'attachment; filename="test.txt"')
                    self.send_header("Content-Type", "text/plain")
                    content = b"LEO download fixture"
                else:
                    self.send_header("Content-Type", "text/html")
                    content = (b"<h1>LEO test form</h1><form action='/submit' method='post'>"
                               b"<label>Name <input name='name' oninput=\"fetch('/submit',{method:'POST'})\"></label>"
                               b"<button>Submit</button></form>"
                               b"<a href='/test.txt' download>Test document</a>"
                               b"<button onclick=\"document.querySelector('#result').textContent='Clicked'\">Show result</button>"
                               b"<div id='result' style='height:1500px'></div>")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)

            def log_message(self, *_):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        address = f"http://127.0.0.1:{server.server_port}/"
        with patch.dict(os.environ, runtime_environment(), clear=True), TemporaryDirectory() as folder:
            async with local_page() as page:
                approvals = []

                async def approve(message):
                    approvals.append(message)
                    return "click Submit" not in message

                engine = BrowserSteps(page, approve, Mock())
                with patch("integrations.skyvern.runner.allowed_url",
                           side_effect=lambda url: url if url.startswith(address) else allowed_url(url)), \
                        patch("integrations.skyvern.runner.Path.cwd", return_value=Path(folder)):
                    await page.context.route("**/*", engine.intercept)
                    await engine.perform("open", address, "")
                    await engine.perform("fill", "Name", "LEO fixture")
                    self.assertEqual(await page.get_by_label("Name").input_value(), "LEO fixture")
                    with self.assertRaises(Declined):
                        await engine.perform("click", "Submit", "")
                    self.assertEqual(submits, [])
                    await engine.perform("download", "Test document", "")
                    await engine.perform("click", "Show result", "")
                    await engine.perform("validate", "Clicked", "")
                    self.assertIn("Scrolled", await engine.perform("scroll", "down", ""))
                artifact, = (Path(folder) / "downloads").iterdir()
                self.assertEqual(artifact.read_text(encoding="utf-8"), "LEO download fixture")
                self.assertEqual(len(approvals), 4)


if __name__ == "__main__":
    unittest.main()
