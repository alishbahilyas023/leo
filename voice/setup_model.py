"""Download the multilingual speech model during explicit setup."""

import argparse

from voice.speech_to_text import BASE_DIR, MODEL_DIR, has_local_model


def main() -> None:
    """Download model weights and tokenizer into the project-local cache."""
    from faster_whisper.utils import download_model

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--multilingual", action="store_true", help="install optional Auto/Urdu support")
    args = parser.parse_args()
    directory, model = (BASE_DIR, "base") if args.multilingual else (MODEL_DIR, "tiny.en")
    if not has_local_model(directory):
        download_model(model, output_dir=str(directory))
    print(f"Speech model ready at {directory}")


if __name__ == "__main__":
    main()
