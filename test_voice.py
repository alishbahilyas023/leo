"""Voice tests that run without audio hardware or model downloads."""

import io
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch

from main import main
from voice.microphone import Microphone, VoiceError
from voice.speech_to_text import Transcriber
from voice.text_to_speech import speak
from voice.wake_word import listen_for_wake_word


class MicrophoneTests(unittest.TestCase):
    def test_already_released_capture_does_not_open_microphone(self):
        release = Event()
        release.set()
        mic = Microphone()
        with patch.object(mic, "start") as start:
            self.assertEqual(mic.record_until(release), b"")
        start.assert_not_called()

    def test_default_device_and_capture(self):
        fake = Mock()
        fake.query_devices.return_value = {"name": "Microphone"}
        mic = Microphone()
        with patch.dict(sys.modules, sounddevice=fake):
            self.assertEqual(mic.status(), "Microphone")
            mic.start()
            fake.RawInputStream.call_args.kwargs["callback"](b"\x01\x00", 1, None, None)
            self.assertEqual(mic.stop(), b"\x01\x00")
        fake.RawInputStream.return_value.close.assert_called_once()

    def test_unavailable_microphone(self):
        fake = Mock()
        fake.check_input_settings.side_effect = RuntimeError("disabled")
        with patch.dict(sys.modules, sounddevice=fake):
            with self.assertRaisesRegex(VoiceError, "Microphone unavailable"):
                Microphone().status()


class RecognitionTests(unittest.TestCase):
    def test_urdu_is_available_as_text_if_windows_has_no_voice(self):
        with patch("voice.text_to_speech.run_speech", return_value="no-urdu-voice") as run:
            with self.assertRaisesRegex(VoiceError, "available as text"):
                speak("\u0627\u0631\u062f\u0648")
        self.assertIn("SelectVoice", run.call_args.args[0])
        self.assertEqual(run.call_args.kwargs["text"], "\u0627\u0631\u062f\u0648")

    def test_transcription_uses_cpu_and_requested_language(self):
        fake = Mock()
        model = fake.WhisperModel.return_value
        model.transcribe.return_value = (iter([Mock(text=" sample ")]), None)
        with patch.dict(sys.modules, faster_whisper=fake), patch.object(Path, "is_file", return_value=True):
            self.assertEqual(Transcriber().transcribe("sample.wav", "ur"), "sample")
        self.assertEqual(fake.WhisperModel.call_args.kwargs["compute_type"], "int8")
        self.assertEqual(model.transcribe.call_args.kwargs["language"], "ur")

    def test_transcription_failure_is_reported(self):
        fake = Mock()
        fake.WhisperModel.side_effect = RuntimeError("invalid model")
        with patch.dict(sys.modules, faster_whisper=fake), patch.object(Path, "is_file", return_value=True):
            with self.assertRaisesRegex(VoiceError, "invalid model"):
                Transcriber().transcribe("sample.wav", "en")

    def test_wake_word_detection_requires_a_recognition_result(self):
        with patch("voice.wake_word.run_speech", side_effect=["", "detected"]) as run:
            self.assertFalse(listen_for_wake_word())
            self.assertTrue(listen_for_wake_word())
        self.assertIn("Hey Leo", run.call_args.args[0])


class VoiceTerminalTests(unittest.TestCase):
    def test_voice_request_reaches_ollama_and_speaks_answer(self):
        with (
            patch("main.OllamaClient") as factory,
            patch("main.capture", return_value=b"samples"),
            patch("main.Transcriber") as transcriber,
            patch("main.speak") as speak,
            patch("builtins.input", side_effect=["/voice", "/exit"]),
            redirect_stdout(io.StringIO()) as output,
        ):
            transcriber.return_value.transcribe_pcm.return_value = "Hello"
            factory.return_value.chat.return_value = "Hi there"
            self.assertEqual(main([]), 0)
        factory.return_value.chat.assert_called_once_with([{"role": "user", "content": "Hello"}])
        speak.assert_called_once_with("Hi there")
        self.assertIn("You (voice)> Hello", output.getvalue())

    def test_capture_error_returns_to_terminal(self):
        with (
            patch("main.OllamaClient") as factory,
            patch("main.capture", side_effect=VoiceError("microphone disabled")),
            patch("builtins.input", side_effect=["/voice", "/exit"]),
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()) as errors,
        ):
            self.assertEqual(main([]), 0)
        factory.return_value.chat.assert_not_called()
        self.assertIn("microphone disabled", errors.getvalue())
