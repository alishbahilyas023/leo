"""Tests for endpointing, sentence streaming, and the timing state machine."""

import unittest
from threading import Event
from unittest.mock import Mock, patch

from core.assistant import Assistant
from llm.ollama_client import OllamaClient, OllamaError
from voice.endpoint import AudioFrame, Endpoint, Utterance, record_speech
from voice.latency import State, VoiceTiming
from voice.streaming import Sentences


class LatencyTests(unittest.TestCase):
    def test_push_to_talk_keeps_audio_without_vad_onset(self):
        release, cancel = Event(), Event()
        detector, on_frames = Mock(), Mock()
        pcm = b"\x01\x00" * 512

        class Stream:
            def __init__(self, *, callback, **kwargs):
                self.callback = callback

            def __enter__(self):
                self.callback(pcm, 512, None, None)
                self.callback(pcm, 512, None, None)
                release.set()
                return self

            def __exit__(self, *_):
                pass

        sounddevice = Mock(RawInputStream=Stream)
        with patch.dict("sys.modules", {"sounddevice": sounddevice}):
            utterance = record_speech(
                cancel, 500, Mock(), detector=detector, on_frames=on_frames, release=release,
            )
        self.assertEqual(utterance.pcm, pcm * 2)
        self.assertEqual(on_frames.call_count, 2)
        detector.score.assert_not_called()

    def test_endpoint_retains_preroll_and_tolerates_short_pauses(self):
        detected = Mock()
        sent = Mock()
        endpoint = Endpoint(500, detected, sent)
        timestamps = iter(range(100))

        def feed(pcm, probability):
            return endpoint.feed(AudioFrame(next(timestamps) * .032, pcm), probability)

        for _ in range(12):
            feed(b"pre", 0.1)
        feed(b"first", 0.8)
        feed(b"second", 0.8)
        for _ in range(15):
            self.assertFalse(feed(b"pause", 0.1))
        self.assertFalse(feed(b"resume", 0.9))
        for _ in range(15):
            self.assertFalse(feed(b"silence", 0.1))
        self.assertTrue(feed(b"last", 0.1))
        utterance = Utterance(tuple(endpoint.frames), 1.0)
        self.assertTrue(utterance.pcm.startswith(b"pre"))
        self.assertIn(b"firstsecond", utterance.pcm)
        self.assertTrue(utterance.pcm.endswith(b"last"))
        self.assertEqual(tuple(frame for call in sent.call_args_list for frame in call.args[0]), utterance.frames)
        self.assertEqual(sorted(frame.timestamp for frame in utterance.frames),
                         [frame.timestamp for frame in utterance.frames])
        detected.assert_called_once()

    def test_silence_alone_does_not_trigger(self):
        endpoint = Endpoint()
        for index in range(30):
            self.assertFalse(endpoint.feed(AudioFrame(index * .032, b"noise"), 0.54 if index % 2 else 0.1))
        self.assertFalse(endpoint.frames)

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
