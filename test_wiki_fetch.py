
import asyncio
from dotenv import load_dotenv
from core.config import ENV_FILE
from yarl import URL
from services.research.http import fetch

async def test_wikipedia_fetch():
    load_dotenv(ENV_FILE)

    # URL to test
    test_url = 'https://vi.wikipedia.org/wiki/Quang_h%E1%BB%A3p'
    
    try:
        print(f"Testing fetch for: {test_url}")
        url, content_type, body = await fetch(test_url)
        print("Success!")
        print(f"Content Type: {content_type}")
        print(f"Body length: {len(body)}")
    except Exception as e:
        print(f"Failed with error: {e}")

if __name__ == "__main__":
    asyncio.run(test_wikipedia_fetch())
