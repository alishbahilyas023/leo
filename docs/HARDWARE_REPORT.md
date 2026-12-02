# Hardware report

Inspected on 2 December 2026 using PowerShell, Windows CIM, and Ollama.

| Item | Detected |
| --- | --- |
| Computer | Dell Latitude 7480 |
| Windows | Windows 10 Education, build 19045 |
| CPU | Intel Core i7-6600U at 2.60 GHz, 2 physical cores |
| RAM | 8 GiB installed, about 7.86 GiB visible to Windows |
| Free RAM | About 591 MiB at inspection time with the 3B runner loaded. This varies with workload. |
| GPU | Intel HD Graphics 520 integrated graphics, shared memory. Ollama reported CPU inference for the existing 3B runner. |
| Storage | 256.06 GB SSD (238.5 GiB). C: had 69.7 GiB free and G: had 30.6 GiB free. |
| Input and output | Realtek microphone array and speakers/headphones detected with OK status. Recording and playback were outside this inspection. |
| Network | TCP port 443 on ollama.com reachable |
| Tools | Python 3.11.9, Git 2.54.0 for Windows, Ollama 0.40.19 |

Use **Qwen2.5 1.5B Q4_K_M** for Phase 1. Its model files are about 986 MB and the model is Apache 2.0 licensed. During the live test, Ollama reported 1.1 GB for the model at a 2,048-token context and 100% CPU execution. Windows reported about 1.2 GiB free at that point. The existing 3B runner reported 2.1 GB at the same context size. Budget roughly 1.2–2 GiB of headroom for the smaller runner and its workload. [Ollama model details](https://ollama.com/library/qwen2.5:1.5b)

Phase 2 uses the multilingual faster-whisper base model on CPU INT8. Its files take about 148 MB on disk. The Realtek microphone stream and Windows speech output call passed hardware checks. The English test utterance transcribed correctly. The Urdu test utterance produced Urdu text with several errors. Only English desktop speech voices were present during inspection. [faster-whisper CPU configuration](https://github.com/SYSTRAN/faster-whisper) · [Model files](https://huggingface.co/Systran/faster-whisper-base/tree/main)
