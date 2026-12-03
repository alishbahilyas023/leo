# Dual speech recognition

The English desktop voice path keeps the Windows wake recognizer and one 16 kHz microphone stream per request. Silero decides where speech starts and ends. The timestamped buffer keeps 320 ms of pre-roll and the speech through the silence boundary. A request has a 15-second capture safety limit. In **Hold to talk**, releasing the button ends capture. The wake path ends after the configured silence.

LEO streams frames in order to the local Parakeet process when it is ready. The adapter uses NVIDIA's checkpoint-specific cache-aware decoder in 80 ms steps. Partials appear temporarily in the GUI. Silero remains responsible for ending capture, even if the model emits its own end-of-utterance token. Empty replies, errors, slow finalization, absent CUDA, and low VRAM all take the Whisper path. CPU INT8 `tiny.en` warms when English voice is armed and receives the entire retained PCM on fallback. Healthy engine processes stay loaded between requests. A stalled Parakeet worker is retired until LEO restarts, and a stalled Whisper worker can restart on a later request.

The default NVIDIA deadline is **2,500 ms after capture ends**. The default Whisper deadline is **12,000 ms from fallback start**. Both are configurable in Settings. Increase **Silence after speech** above 500 ms if you pause between words.

## Optional NVIDIA setup

The regular Windows installation needs only the existing voice requirements. This laptop's Intel HD Graphics 520 cannot run the CUDA path. On a different Windows machine with CUDA working in WSL2, prepare a separate Linux environment using NVIDIA's pinned Voice Agent runtime. The optional runtime requires Python 3.12 or 3.13. Use NVIDIA's installation prerequisites and hardware guidance. [CUDA on WSL](https://docs.nvidia.com/cuda/wsl-user-guide/index.html) · [NVIDIA runtime installation](https://docs.nvidia.com/nemo/labs-voice-agent/get-started/installation)

In WSL, from the directory where you want to keep the optional runtime:

```sh
git clone https://github.com/NVIDIA-NeMo/labs-Voice-Agent.git
cd labs-Voice-Agent
git checkout 5b287909a9b5ffa80d6d922af1d80fd6bfc84feb
uv sync --locked
uv run --no-sync python -c "import torch; assert torch.cuda.is_available(); print(torch.cuda.get_device_name())"
mkdir -p models
curl -fL https://huggingface.co/nvidia/parakeet_realtime_eou_120m-v1/resolve/main/parakeet_realtime_eou_120m-v1.nemo -o models/parakeet_realtime_eou_120m-v1.nemo
```

In Windows PowerShell, set these paths for your installation before starting LEO. The example assumes the project drive is mounted at `/mnt/g` in WSL.

```powershell
$env:LEO_NEMO_WSL_DISTRO = "Ubuntu"
$env:LEO_NEMO_WSL_PROJECT = "/mnt/g/OneDrive/Desktop/Leo"
$env:LEO_NEMO_PYTHON = "/home/you/labs-Voice-Agent/.venv/bin/python"
$env:LEO_NEMO_MODEL = "/home/you/labs-Voice-Agent/models/parakeet_realtime_eou_120m-v1.nemo"
.\.venv\Scripts\python.exe -m desktop.app
```

The adapter restores local weights and uses private process pipes. Model downloading happens at setup. LEO defaults to requiring 2,048 MiB of free CUDA memory before loading Parakeet, a configurable guard via `LEO_NEMO_MIN_FREE_MIB`. This value is an application threshold. [Checkpoint](https://huggingface.co/nvidia/parakeet_realtime_eou_120m-v1) · [NVIDIA streaming decoder](https://github.com/NVIDIA-NeMo/labs-Voice-Agent/blob/5b287909a9b5ffa80d6d922af1d80fd6bfc84feb/nemo_voice_agent/pipecat/services/nemo/streaming_asr.py)

## Measurements

Controlled local PCM replay at microphone speed on the Dell Latitude 7480 used real Silero and CPU Whisper. The long sample joins three distinct phrases and includes two controlled 650 ms pauses, with the silence setting at 1,100 ms. A separate GUI continuation used one capture stream, selected Whisper once, received Qwen's answer, and completed pyttsx3 playback. The Windows wake recognizer passed a local “Hey LEO” WAV fixture.

| Input | Audio retained | Whisper inference | Worker RSS after inference |
| --- | ---: | ---: | ---: |
| Short English question | 2.85 s | 1.12 s | 138.6 MiB |
| Same question with background noise added | 2.85 s | 0.70 s | 139.1 MiB |
| Long question with pauses | 7.65 s | 0.95 s | 139.6 MiB |

Observed Windows process peak working set was about 216 MiB. The Windows CUDA probe returned unavailable. Actual Parakeet inference time, CPU RAM, and GPU VRAM remain unmeasured on this machine. NVIDIA success, empty output, mid-capture failure, low VRAM, and a final arriving after three seconds were exercised with test doubles.

To compare engines on a CUDA machine, use the same question once with the NVIDIA configuration and once with `LEO_NEMO_MODEL` unset. The ignored local `data/logs/voice-latency.jsonl` records the selected engine, fallback reason, post-endpoint delay, model loading time, CPU working set, and available NVIDIA allocator metrics. Audio, partials, and final transcripts stay out of the timing log.
