"""Exercise shared audio, deadlines, worker failure, and exactly-once selection."""

import base64
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic
from unittest.mock import Mock, patch

from voice.dual_stt import DualSTT
from voice.endpoint import AudioFrame, Utterance
from voice.microphone import VoiceError
from voice.stt_process import EngineError
from voice.stt_worker import EngineUnavailable, PARAKEET_FILE, ParakeetEngine


def worker():
    return Mock(ready=True, failure=None, closed=False, **{"pending.return_value": ()})


class DualSTTTests(unittest.TestCase):
    def setUp(self):
        self.engines = DualSTT()
        self.engines.whisper = worker()
        self.engines.nvidia = worker()
        self.engines.gpu_checked = True
        self.cancel = Event()
        self.partial = Mock()
        self.turn = self.engines.turn(self.cancel, self.partial)
        self.audio = Utterance(
            tuple(AudioFrame(index * .032, bytes([index % 255]) * 1024) for index in range(14)),
            monotonic(),
        )

    def _feed(self):
        self.turn.feed(self.audio.frames[:6])
        self.turn.feed(self.audio.frames[6:])

    def _reply(self, kind, text):
        return {"kind": kind, "turn": self.turn.turn_id, "text": text}

    def test_short_primary_accepts_one_final_and_keeps_whisper_idle(self):
        primary = self.engines.nvidia
        primary.pending.return_value = [self._reply("partial", "Test")]
        primary.receive.return_value = self._reply("final", "Test question")
        self._feed()
        result = self.turn.select(self.audio)
        self.assertEqual((result.engine, result.text), ("parakeet", "Test question"))
        self.partial.assert_called_with("Test")
        data = [call.kwargs for call in primary.send.call_args_list if call.kwargs["action"] == "audio"]
        self.assertEqual(b"".join(base64.b64decode(frame["pcm"]) for frame in data), self.audio.pcm)
        self.assertEqual([frame["timestamp"] for frame in data], [0, .192])
        self.engines.whisper.send.assert_not_called()
        with self.assertRaises(RuntimeError):
            self.turn.select(self.audio)

    def test_primary_scheduled_after_three_seconds_falls_back_to_all_pcm(self):
        primary = self.engines.nvidia

        def late(deadline, stop):
            self.assertAlmostEqual(deadline - self.audio.ended_at, 2.5)
            actual_completion = self.audio.ended_at + 3.25
            if actual_completion > deadline:
                raise EngineError("timeout")
            return self._reply("final", "Late response")

        primary.receive.side_effect = late
        self.engines.whisper.receive.return_value = self._reply("final", "Whisper result")
        self._feed()
        result = self.turn.select(self.audio)
        primary.close.assert_called_once()
        self.assertEqual(result.engine, "whisper")
        self.assertEqual(result.attempts[0]["outcome"], "timeout")
        self.assertEqual(base64.b64decode(self.engines.whisper.send.call_args.kwargs["pcm"]), self.audio.pcm)

    def test_primary_failure_during_capture_keeps_all_subsequent_audio(self):
        primary = self.engines.nvidia
        primary.send.side_effect = EngineError("parakeet_inference_failed")
        self.engines.whisper.receive.return_value = self._reply("final", "Fallback")
        self._feed()
        result = self.turn.select(self.audio)
        self.assertEqual(result.engine, "whisper")
        self.assertEqual(result.attempts[0]["outcome"], "parakeet_inference_failed")
        self.assertEqual(base64.b64decode(self.engines.whisper.send.call_args.kwargs["pcm"]), self.audio.pcm)

    def test_empty_transcripts_stay_empty(self):
        self.engines.nvidia.receive.return_value = self._reply("final", " ")
        self.engines.whisper.receive.return_value = self._reply("final", "")
        self._feed()
        result = self.turn.select(self.audio)
        self.assertIsNone(result.engine)
        self.assertEqual(result.text, "")
        self.assertEqual([row["outcome"] for row in result.attempts], ["empty", "empty"])

    def test_no_cuda_skips_primary_and_whisper_timeout_is_reported(self):
        factory = Mock(return_value=worker())
        engines = DualSTT(factory)
        with patch("voice.dual_stt.cuda_driver_available", return_value=False):
            engines.prepare()
        factory.assert_called_once()
        self.assertIsNone(engines.nvidia)
        self.assertEqual(engines.gpu_reason, "cuda_unavailable")
        engines.whisper.receive.side_effect = EngineError("timeout")
        notes = Mock()
        turn = engines.turn(Event())
        turn.feed(self.audio.frames)
        with self.assertRaisesRegex(VoiceError, "Whisper timed out"):
            turn.select(self.audio, whisper_timeout=1.5, on_attempt=notes)
        engines.whisper.close.assert_called_once()
        self.assertEqual(notes.call_args.args[0]["outcome"], "timeout")

    def test_canceled_turn_never_runs_fallback(self):
        self._feed()
        self.cancel.set()
        result = self.turn.select(self.audio)
        self.assertIsNone(result.engine)
        self.engines.whisper.send.assert_not_called()
        self.assertEqual(self.engines.nvidia.send.call_args.kwargs["action"], "abort")

    def test_nvidia_worker_refuses_insufficient_vram_before_model_load(self):
        torch = Mock()
        torch.cuda.is_available.return_value = True
        torch.cuda.mem_get_info.return_value = (512 * 1024**2, 2048 * 1024**2)
        with TemporaryDirectory() as temp, patch.dict("sys.modules", {"torch": torch}):
            checkpoint = Path(temp) / PARAKEET_FILE
            checkpoint.touch()
            with self.assertRaisesRegex(EngineUnavailable, "insufficient_free_vram"):
                ParakeetEngine(checkpoint, 2048)

    def test_nvidia_adapter_feeds_exact_chunks_and_flushes_residual_audio(self):
        engine = object.__new__(ParakeetEngine)
        engine.torch = Mock()
        engine.service = Mock()
        engine.service.transcribe.side_effect = [
            Mock(text="First<EOU>"), Mock(text="word"),
            Mock(text=""), Mock(text=""), Mock(text=""),
        ]
        engine.begin()
        chunk = b"\x01\x00" * 1280
        residual = b"\x02\x00" * 10
        self.assertEqual(engine.feed(chunk + residual), "First")
        self.assertEqual(engine.finish(), "First word")
        self.assertEqual(engine.service.transcribe.call_args_list[0].args[0], chunk)
        self.assertEqual(engine.service.transcribe.call_args_list[1].args[0],
                         residual.ljust(len(chunk), b"\0"))
        self.assertEqual(engine.service.transcribe.call_count, 5)
        engine.service.reset_state.assert_called_once()
