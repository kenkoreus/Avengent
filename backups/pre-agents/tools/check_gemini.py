"""Manual Gemini smoke check. Importing this module never sends requests."""

import asyncio
import os

from dotenv import load_dotenv

from avengent.config import ENV_FILE, Settings
from avengent.domain import Pause
from avengent.providers.gemini import Gemini


async def main(check_only=False):
    load_dotenv(ENV_FILE)
    settings = Settings.read(os.environ)
    if settings is None:
        raise SystemExit("AI is disabled.")
    provider = Gemini(settings)
    if check_only:
        await provider.preflight()
        print("Billing verification passed. No generation requested.")
        return
    text, inputs, outputs = await provider.generate(
        {
            "contents": [
                {"parts": [{"text": "Hãy trả lời đúng một câu: AVENGENT đã kết nối Gemini thành công."}]}
            ],
            "generationConfig": {"maxOutputTokens": min(128, settings.output_limit)},
        }
    )
    if not text.strip():
        raise SystemExit("Empty Gemini response.")
    print(f"Text received. Input tokens {inputs}, output tokens {outputs}.")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--check-only", action="store_true")
    try:
        asyncio.run(main(parser.parse_args().check_only))
    except Pause as exc:
        raise SystemExit(str(exc)) from None
    except Exception as exc:
        raise SystemExit(type(exc).__name__) from None
