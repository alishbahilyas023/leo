"""A separate, headed Playwright Chrome session for browser workflows."""

import re
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from pathlib import Path
from threading import Event
from time import monotonic
from urllib.parse import urlencode, urljoin, urlsplit

from security.permissions import ToolError
from tools.browser import VIDEO_ID, youtube_link_id

GOOGLE = "https://www.google.com/search?"
YOUTUBE = "https://www.youtube.com/"
YOUTUBE_RESULTS = "ytd-video-renderer a#video-title, yt-lockup-view-model a.yt-lockup-view-model__title"
YOUTUBE_TRANSIENT_NAVIGATION = re.compile(
    r"net::ERR_(?:TIMED_OUT|CONNECTION_(?:RESET|CLOSED|ABORTED)|NETWORK_CHANGED|HTTP2_PROTOCOL_ERROR)\b"
    r'|interrupted by another navigation to "chrome-error://chromewebdata/"'
)
YOUTUBE_SKIP = (
    "#movie_player :is(button.ytp-skip-ad-button, button.ytp-ad-skip-button, "
    "button.ytp-skip-ad-button-modern, button.ytp-ad-skip-button-modern, "
    "button[aria-label='Skip' i], button[aria-label='Skip ad' i], button[aria-label='Skip ads' i]):enabled"
)
YOUTUBE_PLAY = "#movie_player button.ytp-play-button[aria-label^='play' i]:enabled"
YOUTUBE_STATE = """video => {
    const player = video.closest('#movie_player');
    return {
        ad: Boolean(player?.classList.contains('ad-showing') || player?.classList.contains('ad-interrupting')),
        paused: video.paused,
        ended: video.ended,
        position: video.currentTime,
    };
}"""


def video_match(title: str, channel: str, query: str) -> int:
    """Rank by the title and channel shown by YouTube, preserving its order on ties."""
    def words(text: str) -> list[str]:
        return re.findall(r"[^\W_]+", text.casefold())

    wanted = words(query)
    title_words = words(title)
    if not wanted:
        return 0
    if wanted == title_words:
        return 3
    phrase = " ".join(wanted)
    if f" {phrase} " in f" {' '.join(title_words)} ":
        return 2
    keywords = set(wanted) - {"the", "a", "an", "by", "and", "official"}
    available = set(title_words + words(channel))
    if keywords and keywords.intersection(title_words) and keywords.issubset(available):
        return 1
    return 0


def public_url(value: str) -> str:
    """Accept ordinary web navigation URLs only."""
    value = value.strip()
    if "://" not in value:
        value = "https://" + value
    try:
        link = urlsplit(value)
        host = link.hostname or ""
        if (link.scheme not in {"http", "https"} or link.username is not None
                or link.port not in {None, 80, 443} or re.search(r"[\s\\]", value)
                or not re.fullmatch(r"(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,63}", host)
                or host.endswith((".local", ".localhost", ".internal"))):
            raise ValueError
    except ValueError:
        raise ToolError("Enter a public HTTP or HTTPS website address.") from None
    return value


def number(value: str, low: int, high: int) -> int:
    if not re.fullmatch(r"[0-9]{1,3}", value) or not low <= int(value) <= high:
        raise ToolError(f"Enter a number between {low} and {high}.")
    return int(value)


class ChromeSession:
    """Keep Playwright objects on one thread across GUI, CLI, and webhook turns."""

    def __init__(self, profile: str | None = None):
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="LEO Chrome")
        self.driver = self.browser = self.context = self.page = None
        self.cancel = Event()
        self.profile = profile
        self.pending_chatgpt = None

    def run(self, operation, args, cancel):
        return self.worker.submit(self.perform, operation, args, cancel).result()

    def perform(self, operation, args, cancel):
        try:
            from playwright.sync_api import Error, sync_playwright
        except ImportError as exc:
            raise ToolError("Install requirements-automation.txt for interactive Chrome controls.") from exc
        self.cancel = cancel
        self.check_cancel()
        try:
            if self.context is None or (not self.profile and not self.browser.is_connected()):
                if self.driver is None:
                    self.driver = sync_playwright().start()
                options = dict(channel="chrome", headless=False, timeout=12_000, chromium_sandbox=True)
                if self.profile:
                    root = os.environ.get("LOCALAPPDATA")
                    if not root:
                        raise ToolError("Windows Local AppData is needed for the ChatGPT browser profile.")
                    path = Path(root) / "LEO" / "browser" / self.profile
                    self.context = self.driver.chromium.launch_persistent_context(
                        str(path), accept_downloads=False, **options,
                    )
                    self.context.on("close", self.clear_context)
                else:
                    self.browser = self.driver.chromium.launch(**options)
                    self.context = self.browser.new_context(accept_downloads=False)
                self.context.set_default_timeout(6_000)
                self.page = None
        except Error as exc:
            raise ToolError("Chrome couldn't start LEO's browser session. Check that Chrome is installed and try again.") from exc
        try:
            return operation(args)
        except Error as exc:
            raise ToolError("Chrome could not complete or verify the action. Check the browser window and connection.") from exc

    def clear_context(self, _):
        self.context = self.page = None

    def close(self):
        if self.driver is not None:
            self.worker.submit(self.driver_cleanup).result()
        self.worker.shutdown()

    def driver_cleanup(self):
        from playwright.sync_api import Error
        if self.driver is not None:
            if self.profile and self.context is not None:
                with suppress(Error):
                    self.context.close()
            with suppress(Error):
                self.driver.stop()
            self.driver = None

    def check_cancel(self):
        if self.cancel.is_set():
            raise ToolError("Task canceled.")

    def active(self):
        if self.page is None or self.page.is_closed():
            self.page = self.context.pages[-1] if self.context.pages else self.context.new_page()
        return self.page

    def navigate(self, value: str):
        self.check_cancel()
        page = self.active()
        url = public_url(value)
        response = page.goto(url, wait_until="domcontentloaded", timeout=9_000)
        if response is not None and not response.ok:
            raise ToolError(f"Chrome reached a page with HTTP status {response.status}.")
        public_url(page.url)
        page.bring_to_front()
        return page

    def open(self, _):
        self.active().bring_to_front()
        return "Chrome automation window is available."

    def chatgpt(self, args):
        """Submit a user-requested prompt through the visible ChatGPT composer once."""
        query = args.get("query")
        if query is not None:
            self.pending_chatgpt = None
        self.page = self.context.new_page()
        page = self.navigate("https://chatgpt.com/")
        if query is None:
            return "Opened ChatGPT in LEO's Chrome window."
        if urlsplit(page.url).hostname != "chatgpt.com":
            return self.defer_chatgpt(query)
        composer = page.locator(
            "#prompt-textarea:visible, textarea#mobile-composer-prompt:visible, textarea[name='prompt']:visible"
        ).first
        send = page.locator(
            "button[data-testid='send-button']:visible, "
            "button[type='submit'][aria-label='Send message' i]:visible"
        ).first
        prompt = "Search the web for " + query
        try:
            composer.fill(prompt, timeout=10_000)
        except self.browser_timeout:
            return self.defer_chatgpt(query)
        self.check_cancel()
        try:
            send.click(timeout=6_000)
        except self.browser_timeout as exc:
            raise ToolError("The search is in ChatGPT's message box, but the Send arrow wasn't available.") from exc
        try:
            page.wait_for_function(
                r"""expected => {
                   const normalize = text => text?.replace(/\s+/g, ' ').trim();
                   const boxes = '#prompt-textarea, textarea#mobile-composer-prompt, textarea[name="prompt"]';
                   return Array.from(document.querySelectorAll('[data-message-author-role="user"], '
                       + 'main p, main div[dir="auto"]')).some(message =>
                       !message.closest(boxes) && normalize(message.textContent) === normalize(expected));
                }""",
                arg=prompt, timeout=6_000,
            )
        except self.browser_timeout as exc:
            raise ToolError("Clicked ChatGPT's Send arrow. Check the open chat to confirm it started.") from exc
        return "Submitted your search in ChatGPT. The chat is open on your laptop."

    def defer_chatgpt(self, query):
        self.pending_chatgpt = (query, monotonic() + 600)
        return ("The ChatGPT message box isn't ready. Check LEO's Chrome window for a sign-in or verification prompt. "
                "Then say Resume ChatGPT search within ten minutes.")

    def resume_chatgpt(self, _):
        pending, self.pending_chatgpt = self.pending_chatgpt, None
        if pending is None or monotonic() >= pending[1]:
            return "There is no pending ChatGPT search. Send the full search request again."
        return self.chatgpt({"query": pending[0]})

    def prepare_chatgpt_sign_in(self, args):
        self.chatgpt({})
        self.pending_chatgpt = (args["query"], monotonic() + 600)
        return "Sign in in LEO's Chrome window, then say Resume ChatGPT search within ten minutes."

    def go(self, args):
        page = self.navigate(args["url"])
        return f"Chrome loaded {urlsplit(page.url).hostname}."

    def new_tab(self, _):
        self.page = self.context.new_page()
        self.page.bring_to_front()
        return f"Opened Chrome tab {len(self.context.pages)}."

    def switch_tab(self, args):
        pages = self.context.pages
        index = number(args["index"], 1, len(pages))
        self.page = pages[index - 1]
        self.page.bring_to_front()
        return f"Switched to Chrome tab {index}."

    def close_tab(self, _):
        if not self.context.pages:
            raise ToolError("There is no open tab in LEO's Chrome session.")
        page = self.active()
        page.close()
        if not page.is_closed():
            raise ToolError("Chrome did not close the tab.")
        self.page = None
        return "Closed the selected Chrome tab."

    def find_text(self, args):
        text = args["text"].strip()
        if not text:
            raise ToolError("Specify the text to find.")
        count = self.active().get_by_text(text, exact=False).filter(visible=True).count()
        return f"Found {count} matching page elements." if count else "No matching text on this page."

    def follow_link(self, args):
        label = args["label"].strip()
        if not label:
            raise ToolError("Specify the link label.")
        page = self.active()
        links = page.get_by_role("link", name=label, exact=True)
        if links.count() != 1:
            raise ToolError("Use the exact label of one link on the current page.")
        href = links.get_attribute("href")
        if not href:
            raise ToolError("That link does not have a navigable address.")
        opened = self.navigate(urljoin(page.url, href))
        return f"Followed the link to {urlsplit(opened.url).hostname}."

    def google(self, args):
        page = self.navigate(GOOGLE + urlencode({"q": args["query"]}))
        destination = urlsplit(page.url)
        if destination.hostname == "www.google.com" and destination.path.startswith("/sorry/"):
            raise ToolError("Google displayed a verification page. Complete it in Chrome to continue the search.")
        if destination.hostname != "www.google.com" or destination.path != "/search":
            raise ToolError("Google search needs attention in the browser.")
        return "Loaded Google search results."

    def open_results(self, args):
        requested = number(args["count"], 1, 3)
        page = self.active()
        if urlsplit(page.url).hostname != "www.google.com" or urlsplit(page.url).path != "/search":
            raise ToolError("Run a Google search in LEO's Chrome session first.")
        links = page.locator("a:has(h3)")
        links.first.wait_for(state="visible")
        urls = []
        for index in range(min(links.count(), 30)):
            href = links.nth(index).get_attribute("href") or ""
            if not href.startswith(("https://", "http://")):
                continue
            with suppress(ToolError):
                url = public_url(href)
                if url not in urls and urlsplit(url).hostname != "www.google.com":
                    urls.append(url)
            if len(urls) == requested:
                break
        if not urls:
            raise ToolError("No supported Google results were visible. Check the search page.")
        opened = []
        for url in urls:
            if self.cancel.is_set():
                break
            self.page = self.context.new_page()
            try:
                loaded = self.navigate(url)
                opened.append(urlsplit(loaded.url).hostname)
            except (ToolError, self.browser_error):
                self.page.close()
                self.page = None
        if not opened:
            raise ToolError("No result pages could be verified.")
        return f"Opened {len(opened)} of {requested} result tabs: {', '.join(opened)}."

    @property
    def browser_error(self):
        from playwright.sync_api import Error
        return Error

    @property
    def browser_timeout(self):
        from playwright.sync_api import TimeoutError
        return TimeoutError

    def youtube_navigate(self, url: str, stage: str):
        """Retry a temporary load failure once for an explicit YouTube navigation."""
        for attempt in range(2):
            try:
                return self.navigate(url)
            except self.browser_error as exc:
                if self.browser is not None and not self.browser.is_connected():
                    raise ToolError("Chrome closed while opening YouTube. Send the command again to reopen it.") from exc
                transient = isinstance(exc, self.browser_timeout) or YOUTUBE_TRANSIENT_NAVIGATION.search(str(exc))
                if attempt or not transient:
                    raise ToolError(f"Chrome couldn't load the YouTube {stage}. Check the connection and try again.") from exc
                self.check_cancel()
                failed_page = self.page
                # Chrome may still be committing its error document on the first tab.
                try:
                    self.page = self.context.new_page()
                except self.browser_error as recovery_error:
                    raise ToolError("Chrome couldn't open another tab to retry YouTube.") from recovery_error
                if failed_page is not None and failed_page.url.startswith("chrome-error://"):
                    with suppress(self.browser_error):
                        failed_page.close()

    def youtube_results(self, index: int = 0):
        """Wait for a usable result instead of taking a snapshot while the list loads."""
        page = self.active()
        url = urlsplit(page.url)
        if url.hostname != "www.youtube.com" or url.path != "/results":
            raise ToolError("Search YouTube in LEO's Chrome session first.")
        results = page.locator(YOUTUBE_RESULTS).filter(visible=True)
        try:
            results.nth(index).wait_for(state="visible", timeout=12_000)
        except self.browser_error as exc:
            if page.is_closed():
                raise ToolError("The YouTube search tab closed before the results loaded.") from exc
            raise ToolError("YouTube opened the search, but the requested video results didn't load. "
                            "Check the YouTube window or try a more specific search.") from exc
        return results

    def youtube_search(self, args):
        query = args["query"]
        page = self.youtube_navigate(YOUTUBE + "results?" + urlencode({"search_query": query}), "search page")
        url = urlsplit(page.url)
        if url.hostname in {"consent.youtube.com", "accounts.google.com"}:
            raise ToolError("YouTube is asking for consent or sign-in in Chrome. Complete the prompt and try again.")
        if url.hostname != "www.youtube.com" or url.path != "/results":
            raise ToolError("YouTube search needs attention in the browser.")
        return "Loaded YouTube search results."

    def youtube_channel(self, args):
        self.youtube_search(args)
        page = self.active()
        channels = page.locator("ytd-channel-renderer a#main-link")
        channels.first.wait_for(state="visible")
        names = channels.all_inner_texts()[:5]
        return "Found channels: " + ", ".join(" ".join(name.split())[:100] for name in names if name.strip())

    def youtube_rank(self, args):
        index = number(args["index"], 1, 10)
        link = self.youtube_results(index - 1).nth(index - 1)
        video = youtube_link_id(urljoin(YOUTUBE, link.get_attribute("href") or ""))
        if video is None:
            raise ToolError("That search result has no playable YouTube video link.")
        return self.youtube_video({"id": video})

    def youtube_search_and_play(self, args):
        query = args["query"].strip()
        if query.casefold() in {"it", "that", "that song", "this song", "the song",
                               "that video", "this video", "the video", "a song"}:
            return "Tell me the song or video title. You can include the artist or channel."
        self.youtube_search({"query": query})
        links = self.youtube_results()
        rows = links.evaluate_all("""links => links.slice(0, 10).map(link => ({
            title: link.getAttribute('title') || link.textContent || '',
            channel: link.closest('ytd-video-renderer, yt-lockup-view-model')
                ?.querySelector('#channel-name, yt-content-metadata-view-model')?.textContent || '',
            href: link.href,
        }))""")
        best = None
        best_score = 0
        for row in rows:
            title = " ".join(row["title"].split())
            identifier = youtube_link_id(row["href"])
            score = video_match(title, row["channel"], query)
            if identifier and score > best_score:
                best, best_score = (title, identifier), score
        if best is None:
            return f'I searched YouTube for "{query[:120]}" but found no clear match. Add the artist or channel.'
        title, identifier = best
        self.youtube_video({"id": identifier})
        return f"Started YouTube playback for {title[:180]}."

    def youtube_match(self, args):
        self.youtube_search({"query": args["title"]})
        links = self.youtube_results()
        titles = [" ".join(title.split()) for title in links.all_inner_texts()[:10]]
        expected = " ".join(args["title"].casefold().split())
        matches = [index for index, title in enumerate(titles, 1) if title.casefold() == expected]
        if len(matches) == 1:
            return self.youtube_rank({"index": str(matches[0])})
        suggestions = "; ".join(f"{index}. {title[:90]}" for index, title in enumerate(titles[:4], 1))
        return f"Choose a video by saying Play result followed by its number. {suggestions}"

    def youtube_video(self, args):
        identifier = args["id"]
        if not VIDEO_ID.fullmatch(identifier):
            raise ToolError("That is not a valid video ID. To search by title, say “Play TITLE on YouTube.”")
        page = self.youtube_navigate(YOUTUBE + "watch?" + urlencode({"v": identifier}), "video page")
        if urlsplit(page.url).hostname in {"consent.youtube.com", "accounts.google.com"}:
            raise ToolError("YouTube is asking for consent or sign-in in Chrome. Complete the prompt and try again.")
        if youtube_link_id(page.url) != identifier:
            raise ToolError("YouTube did not open the selected video.")
        return self.media("play")

    def media(self, operation: str, value: int = 0):
        page = self.active()
        url = urlsplit(page.url)
        if url.hostname != "www.youtube.com" or (url.path != "/watch" and not url.path.startswith("/shorts/")):
            raise ToolError("Open a YouTube video in LEO's Chrome session first.")
        video = page.locator("video.html5-main-video").filter(visible=True).first
        try:
            video.wait_for(state="visible", timeout=12_000)
        except self.browser_error as exc:
            if page.is_closed():
                raise ToolError("The YouTube tab closed before playback started.") from exc
            raise ToolError("YouTube opened the video page, but the player didn't appear. "
                            "Check Chrome for a playback or sign-in prompt.") from exc
        if operation == "pause":
            video.evaluate("video => video.pause()")
            if not video.evaluate("video => video.paused"):
                raise ToolError("YouTube did not confirm the pause.")
            return "YouTube playback paused."
        elif operation == "play":
            self.start_youtube_playback(page, video)
            return "YouTube playback started."
        elif operation == "volume":
            video.evaluate("(video, level) => {video.volume = level; video.muted = false}", value / 100)
            if abs(video.evaluate("video => video.volume") - value / 100) > 0.01:
                raise ToolError("Could not verify the YouTube volume.")
            return f"YouTube volume set to {value}%."
        raise ToolError("Unsupported YouTube playback action.")

    def start_youtube_playback(self, page, video):
        """Start playback without toggling it and verify motion after any pre-roll."""
        started = monotonic()
        deadline = started + 12
        in_ad = False
        position = None
        next_play = next_skip = started
        play_requested = False
        while monotonic() < deadline:
            self.check_cancel()
            try:
                state = video.evaluate(YOUTUBE_STATE, timeout=1_500)
            except self.browser_timeout:
                # The active video element can disappear briefly between ad and content.
                position = None
                continue
            except self.browser_error as exc:
                if page.is_closed():
                    raise ToolError("The YouTube tab closed before playback could be verified.") from exc
                raise ToolError("The YouTube player changed while Chrome was verifying playback. Try Resume YouTube.") from exc
            now = monotonic()
            if state["ad"] != in_ad:
                in_ad = state["ad"]
                position = None
                play_requested = False
                next_play = now
                deadline = max(deadline, started + 65 if in_ad else now + 12)

            if in_ad and now >= next_skip and self.press_youtube_button(page, YOUTUBE_SKIP):
                next_skip = now + 0.8
                page.wait_for_timeout(200)
                continue

            if state["paused"] or state["ended"]:
                position = None
                if now >= next_play:
                    if play_requested:
                        # If autoplay was blocked, use the player's explicit Play control.
                        self.press_youtube_button(page, YOUTUBE_PLAY)
                    try:
                        video.evaluate(
                            "video => { if (video.paused || video.ended) void video.play().catch(() => {}); }",
                            timeout=1_500,
                        )
                    except self.browser_timeout:
                        pass
                    play_requested = True
                    next_play = now + 1
            elif not in_ad:
                if position is not None and state["position"] - position >= 0.12:
                    return
                if position is None or state["position"] < position:
                    position = state["position"]
            page.wait_for_timeout(200)

        if in_ad:
            raise ToolError("The video is open. YouTube is still showing an ad, so I couldn't confirm playback yet.")
        raise ToolError("The video is open, but playback hasn't started. Check the YouTube window for a prompt.")

    def press_youtube_button(self, page, selector: str) -> bool:
        button = page.locator(selector).filter(visible=True).first
        try:
            if not button.is_visible() or not button.is_enabled(timeout=800):
                return False
            button.click(timeout=800)
        except self.browser_error:
            # The player can replace its controls during the ad-to-video transition.
            return False
        return True
