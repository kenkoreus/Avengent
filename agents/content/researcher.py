from services.research.sources import research


async def collect(job, search, retries):
    sources, status = await research(job, search)
    if (
        not any(s["status"] == "OK" for s in sources)
        and (status == "SEARCH_FAILED" or any(s["status"] == "FAILED" for s in sources))
        and job["attempts"] < retries
    ):
        raise OSError("retrieval")
    return sources, status
