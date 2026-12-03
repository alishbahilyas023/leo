"""Tests for endpointing, sentence streaming, and the timing state machine."""

import unittest
from threading import Event
from unittest.mock import Mock, patch

from core.assistant import Assistant
from llm.ollama_client import OllamaClient, OllamaError
from voice.endpoint import Endpoint
from voice.latency import State, VoiceTiming
from voice.streaming import Sentences


class LatencyTests(unittest.TestCase):
    def test_endpoint_retains_preroll_and_tolerates_short_pauses(self):
        detected = Mock()
        endpoint = Endpoint(500, detected)
        for _ in range(12):
            endpoint.feed(b"pre", 0.1)
        endpoint.feed(b"first", 0.8)
        endpoint.feed(b"second", 0.8)
        for _ in range(10):
            self.assertFalse(endpoint.feed(b"pause", 0.1))
        self.assertFalse(endpoint.feed(b"resume", 0.9))
        for _ in range(15):
            self.assertFalse(endpoint.feed(b"silence", 0.1))
        self.assertTrue(endpoint.feed(b"last", 0.1))
        self.assertTrue(endpoint.audio.startswith(b"pre"))
        self.assertIn(b"firstsecond", endpoint.audio)
        detected.assert_called_once()

    def test_silence_alone_does_not_trigger(self):
        endpoint = Endpoint()
        for _ in range(30):
            self.assertFalse(endpoint.feed(b"quiet", 0.1))
        self.assertFalse(endpoint.audio)

    def test_sentence_split_waits_for_decimals_and_abbreviations(self):
        sentences = Sentences()
        self.assertEqual(sentences.add("Dr. Ali measured 3."), [])
        self.assertEqual(sentences.add("5 meters. Then "), ["Dr. Ali measured 3.5 meters."])
        self.assertEqual(sentences.add("he left."), [])
        self.assertEqual(sentences.finish(), "Then he left.")
        self.assertEqual(sentences.add("1. The moon orbits Earth. "), ["1. The moon orbits Earth."])

    def test_ndjson_stream_and_history(self):
        with patch("llm.ollama_client.http.client.HTTPConnection") as factory:
            connection = factory.return_value
            connection.sock = None
            response = connection.getresponse.return_value.__enter__.return_value
            response.status = 200
            response.readline.side_effect = [
                b'{"message":{"content":"Hello"},"done":false}',
                b'{"message":{"content":"."},"done":true}',
            ]
            session = Assistant(OllamaClient("qwen2.5:1.5b"))
            self.assertEqual(list(session.stream_reply("Hi", Event())), ["Hello", "."])
            self.assertEqual(session.history[-1]["content"], "Hello.")
            connection.close.assert_called_once()

    def test_interrupted_stream_does_not_save_history(self):
        client = Mock()
        client.stream_chat.return_value = iter(["Hi"])
        session = Assistant(client)
        cancel = Event()
        stream = session.stream_reply("Hello", cancel)
        self.assertEqual(next(stream), "Hi")
        cancel.set()
        self.assertEqual(list(stream), [])
        self.assertFalse(session.history)

    def test_early_eof_is_reported(self):
        with patch("llm.ollama_client.http.client.HTTPConnection") as factory:
            connection = factory.return_value
            connection.sock = None
            response = connection.getresponse.return_value.__enter__.return_value
            response.status = 200
            response.readline.return_value = b""
            with self.assertRaisesRegex(OllamaError, "ended"):
                list(OllamaClient("qwen2.5:1.5b").stream_chat([], Event()))

    def test_voice_state_and_timings_keep_only_first_callback(self):
        timing = VoiceTiming()
        timing.advance(State.WAKE_DETECTED)
        timing.mark("wake_word_detected")
        with self.assertRaises(RuntimeError):
            timing.advance(State.SPEAKING)
        timing.advance(State.LISTENING)
        timing.mark("listening_started")
        original = timing.report("test")
        timing.mark("listening_started")
        self.assertEqual(timing.report("test"), original)
        timing.advance(State.IDLE)
