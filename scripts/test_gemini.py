"""
scripts/test_gemini.py - Test the Gemini API key in .env.
Run python scripts/test_gemini.py from the project root.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import settings


def main():
    if not settings.GEMINI_API_KEY or settings.GEMINI_API_KEY == "YOUR_GEMINI_API_KEY_HERE":
        print("Error: Set GEMINI_API_KEY in .env.")
        sys.exit(1)

    from google import genai

    client = genai.Client(api_key=settings.GEMINI_API_KEY)
    resp = client.models.generate_content(
        model=settings.GEMINI_MODEL,
        contents="Reply with one English sentence: Connected to iPET CARE!",
    )
    print("Gemini response:", resp.text)


if __name__ == "__main__":
    main()
