"""A separate, headed Playwright Chrome session for browser workflows."""

import re
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from threading import Event
from time import monotonic
from urllib.parse import urlencode, urljoin, urlsplit

from security.permissions import ToolError
from tools.browser import VIDEO_ID, youtube_link_id

GOOGLE = "https://www.google.com/search?"
YOUTUBE = "https://www.youtube.com/"
YOUTUBE_RESULTS = "ytd-video-renderer a#video-title"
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

    def __init__(self):
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="LEO Chrome")
        self.driver = self.browser = self.context = self.page = None
        self.cancel = Event()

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
            if self.browser is None or not self.browser.is_connected():
                if self.driver is None:
                    self.driver = sync_playwright().start()
                self.browser = self.driver.chromium.launch(
                    channel="chrome", headless=False, timeout=12_000, chromium_sandbox=True,
                )
                self.context = self.browser.new_context(accept_downloads=False)
                self.context.set_default_timeout(6_000)
                self.page = None
            return operation(args)
        except Error as exc:
            raise ToolError("Chrome could not complete or verify the action. Check the browser window and connection.") from exc

    def close(self):
        if self.driver is not None:
            self.worker.submit(self.driver_cleanup).result()
        self.worker.shutdown()

    def driver_cleanup(self):
        from playwright.sync_api import Error
        if self.driver is not None:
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

    def youtube_search(self, args):
        query = args["query"]
        page = self.navigate(YOUTUBE + "results?" + urlencode({"search_query": query}))
        url = urlsplit(page.url)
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
        page = self.active()
        if urlsplit(page.url).hostname != "www.youtube.com" or urlsplit(page.url).path != "/results":
            raise ToolError("Search YouTube in LEO's Chrome session first.")
        link = page.locator(YOUTUBE_RESULTS).nth(index - 1)
        link.wait_for(state="visible")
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
        links = self.active().locator(YOUTUBE_RESULTS)
        links.first.wait_for(state="visible")
        rows = links.evaluate_all("""links => links.slice(0, 10).map(link => ({
            title: link.getAttribute('title') || link.textContent || '',
            channel: link.closest('ytd-video-renderer')?.querySelector('#channel-name')?.textContent || '',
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
        links = self.active().locator(YOUTUBE_RESULTS)
        links.first.wait_for(state="visible")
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
        page = self.navigate(YOUTUBE + "watch?" + urlencode({"v": identifier}))
        if youtube_link_id(page.url) != identifier:
            raise ToolError("YouTube did not open the selected video.")
        return self.media("play")

    def media(self, operation: str, value: int = 0):
        page = self.active()
        url = urlsplit(page.url)
        if url.hostname != "www.youtube.com" or (url.path != "/watch" and not url.path.startswith("/shorts/")):
            raise ToolError("Open a YouTube video in LEO's Chrome session first.")
        video = page.locator("video.html5-main-video").filter(visible=True).first
        video.wait_for(state="attached")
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
        deadline = started + 7
        in_ad = False
        position = None
        next_play = next_skip = started
        play_requested = False
        while monotonic() < deadline:
            self.check_cancel()
            state = video.evaluate(YOUTUBE_STATE, timeout=1_500)
            now = monotonic()
            if state["ad"] != in_ad:
                in_ad = state["ad"]
                position = None
                play_requested = False
                next_play = now
                deadline = max(deadline, started + 65 if in_ad else now + 7)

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
                    video.evaluate(
                        "video => { if (video.paused || video.ended) void video.play().catch(() => {}); }",
                        timeout=1_500,
                    )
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
        if not button.is_visible() or not button.is_enabled():
            return False
        try:
            button.click(timeout=800)
        except self.browser_error:
            # The player can replace its controls during the ad-to-video transition.
            return False
        return True
