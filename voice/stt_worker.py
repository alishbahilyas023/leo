"""Host local Whisper or NVIDIA streaming inference behind a private pipe."""

import argparse
import base64
import json
import os
import sys
from contextlib import redirect_stdout
from pathlib import Path
from time import perf_counter

MIB = 1024 * 1024
PARAKEET_FILE = "parakeet_realtime_eou_120m-v1.nemo"
MAX_PCM_BYTES = 16_000 * 2 * 15


class EngineUnavailable(Exception):
    """The optional inference backend cannot start on this device."""


class WhisperEngine:
    def __init__(self):
        from voice.speech_to_text import Transcriber

        self.model = Transcriber()
        self.model.load("en")

    def transcribe(self, pcm: bytes) -> str:
        return self.model.transcribe_pcm(pcm, "en", endpointed=True)

    def resources(self):
        return _resources()


def _resources():
    data = {}
    try:
        import psutil

        memory = psutil.Process().memory_info()
        data["rss_mib"] = round(memory.rss / MIB, 1)
        if hasattr(memory, "peak_wset"):
            data["process_peak_rss_mib"] = round(memory.peak_wset / MIB, 1)
    except (ImportError, OSError):
        pass
    return data


class ParakeetEngine:
    """Adapt NVIDIA's cache-aware realtime service to one 16 kHz PCM turn."""

    CHUNK_BYTES = 1280 * 2  # NVIDIA's 80 ms FastConformer step

    def __init__(self, checkpoint: Path, minimum_mib: int):
        if checkpoint.name != PARAKEET_FILE or not checkpoint.is_file():
            raise EngineUnavailable("local_parakeet_checkpoint_missing")
        try:
            import torch
        except ImportError as exc:
            raise EngineUnavailable("pytorch_unavailable") from exc
        if not torch.cuda.is_available():
            raise EngineUnavailable("cuda_unavailable")
        self.torch = torch
        free, total = torch.cuda.mem_get_info()
        if free < minimum_mib * MIB:
            raise EngineUnavailable("insufficient_free_vram")
        self.device_memory = {
            "device_vram_mib": round(total / MIB, 1),
            "free_vram_before_load_mib": round(free / MIB, 1),
        }
        try:
            from nemo_voice_agent.pipecat.services.nemo.streaming_asr import NemoStreamingASRService
        except ImportError as exc:
            raise EngineUnavailable("nvidia_streaming_runtime_unavailable") from exc
        self.service = NemoStreamingASRService(
            model=str(checkpoint), att_context_size=[70, 1], device="cuda",
            sample_rate=16_000, frame_len_in_secs=0.08, chunk_size_in_secs=0.08,
        )

    def begin(self):
        self.service.reset_state()
        self.torch.cuda.reset_peak_memory_stats()
        self.pending = bytearray()
        self.fragments = []
        self.compute_ms = 0.0

    def feed(self, pcm: bytes) -> str:
        self.pending.extend(pcm)
        while len(self.pending) >= self.CHUNK_BYTES:
            chunk = bytes(self.pending[:self.CHUNK_BYTES])
            del self.pending[:self.CHUNK_BYTES]
            started = perf_counter()
            result = self.service.transcribe(chunk)
            self.compute_ms += (perf_counter() - started) * 1000
            self.fragments.append(result.text.replace("<EOU>", " ").replace("<EOB>", " "))
        return " ".join("".join(self.fragments).split())

    def finish(self) -> str:
        # Flush the residual microphone samples and the model's right context.
        # The synthetic tail exists only in this GPU decoder, never in fallback PCM.
        padding = (-len(self.pending) % self.CHUNK_BYTES) + self.CHUNK_BYTES * 3
        return self.feed(bytes(padding))

    def resources(self):
        return {
            **_resources(), **self.device_memory,
            "gpu_peak_reserved_mib": round(self.torch.cuda.max_memory_reserved() / MIB, 1),
            "inference_ms": round(self.compute_ms, 1),
        }


def _pcm(message):
    pcm = base64.b64decode(message["pcm"], validate=True)
    if len(pcm) > MAX_PCM_BYTES + 16_384 or len(pcm) % 2:
        raise ValueError("invalid PCM")
    return pcm


def serve(args, output):
    """Handle one active utterance at a time without writing private text to logs."""
    def emit(kind, **fields):
        print(json.dumps({"kind": kind, **fields}), file=output, flush=True)

    try:
        started = perf_counter()
        engine = WhisperEngine() if args.engine == "whisper" else ParakeetEngine(args.checkpoint, args.minimum_mib)
    except EngineUnavailable as exc:
        emit("startup_error", reason=str(exc))
        return 1
    except Exception:
        emit("startup_error", reason=f"{args.engine}_load_failed")
        return 1
    emit("ready", load_ms=round((perf_counter() - started) * 1000, 1))
    active = None
    last_partial = ""
    for line in sys.stdin:
        turn = None
        try:
            message = json.loads(line)
            turn, action = message["turn"], message["action"]
            if args.engine == "whisper" and action == "transcribe":
                started = perf_counter()
                text = engine.transcribe(_pcm(message))
                resources = engine.resources()
                resources["inference_ms"] = round((perf_counter() - started) * 1000, 1)
                emit("final", turn=turn, text=text, resources=resources)
            elif args.engine == "parakeet" and action == "begin":
                engine.begin()
                active, last_partial = turn, ""
            elif active is not None and turn == active:
                if action == "audio":
                    partial = engine.feed(_pcm(message))
                    if partial and partial != last_partial:
                        emit("partial", turn=turn, text=partial)
                        last_partial = partial
                elif action == "finish":
                    emit("final", turn=turn, text=engine.finish(), resources=engine.resources())
                    active = None
                elif action == "abort":
                    active = None
        except Exception:
            emit("error", turn=turn, reason=f"{args.engine}_inference_failed")
            active = None
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=("whisper", "parakeet"))
    parser.add_argument("--checkpoint", type=Path, default=Path(PARAKEET_FILE))
    parser.add_argument("--minimum-mib", type=int, default=2048)
    args = parser.parse_args()
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    with redirect_stdout(sys.stderr):
        return serve(args, sys.__stdout__)


if __name__ == "__main__":
    raise SystemExit(main())
