"""Download the multilingual speech model during explicit setup."""

from voice.speech_to_text import MODEL_DIR, has_local_model


def main() -> None:
    """Download model weights and tokenizer into the project-local cache."""
    from faster_whisper.utils import download_model

    if not has_local_model():
        download_model("base", output_dir=str(MODEL_DIR))
    print(f"Speech model ready at {MODEL_DIR}")


if __name__ == "__main__":
    main()
