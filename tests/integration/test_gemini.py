if __name__ == "__main__":
    import os
    from dotenv import load_dotenv
    from google import genai

    print("1. Starting Gemini test...", flush=True)

    load_dotenv()

    api_key = os.getenv("GEMINI_API_KEY")
    model = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")

    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is missing from .env")

    print(f"2. Model: {model}", flush=True)
    print("3. Sending request to Gemini...", flush=True)

    client = genai.Client(api_key=api_key)

    response = client.models.generate_content(
        model=model,
        contents="Hãy trả lời đúng một câu: AVENGENT đã kết nối Gemini thành công."
    )

    print("4. Gemini response:", response.text, flush=True)
    print("5. Usage:", response.usage_metadata, flush=True)
