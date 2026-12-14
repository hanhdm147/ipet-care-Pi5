"""
scripts/test_gemini.py - Kiem tra nhanh ket noi Gemini API Key trong file .env.
Chay tu thu muc goc du an: python scripts/test_gemini.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import settings


def main():
    if not settings.GEMINI_API_KEY or settings.GEMINI_API_KEY == "YOUR_GEMINI_API_KEY_HERE":
        print("LOI: Ban chua dien GEMINI_API_KEY trong file .env!")
        sys.exit(1)

    from google import genai

    client = genai.Client(api_key=settings.GEMINI_API_KEY)
    resp = client.models.generate_content(
        model=settings.GEMINI_MODEL,
        contents="Tra loi dung 1 cau tieng Viet: Ket noi iPET CARE thanh cong!",
    )
    print("Phan hoi tu Gemini:", resp.text)


if __name__ == "__main__":
    main()
