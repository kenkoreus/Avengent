"""Source collection and optional search provider."""

import asyncio
import json
import logging
from typing import Protocol

from yarl import URL

from avengent.domain import InvalidAction, now
from avengent.research import http
from avengent.research.extract import extract


class Search(Protocol):
    name: str

    async def find(self, topic: str, language: str) -> list[str]: ...


class Wikipedia:
    name = "WIKIPEDIA"

    async def find(self, topic, language):
        lang = "vi" if language.lower().startswith(("vi", "tiếng việt")) else "en"
        root = f"https://{lang}.wikipedia.org"
        query = URL(root + "/w/api.php").with_query(
            action="query", list="search", format="json", srsearch=topic[:200], srlimit=2
        )
        _, _, body = await http.fetch(str(query))
        return [f"{root}/?curid={int(item['pageid'])}" for item in json.loads(body)["query"]["search"][:2]]


def references(raw):
    try:
        urls = list(dict.fromkeys(str(http.checked(u)) for u in raw.split()))
        if len(urls) <= 3:
            return urls
    except (ValueError, TypeError, UnicodeError):
        pass
    raise InvalidAction("Tối đa 3 URL HTTP(S) công khai, cách nhau bằng dấu cách.")


async def research(job, provider, *, exclude=()):
    options = job["options"]
    urls = list(options["urls"])
    status = "DISABLED"
    if provider:
        try:
            discovered = await provider.find(job["topic"], options["language"])
            urls.extend(str(http.checked(url)) for url in discovered[:2])
            status = f"{provider.name}_COMPLETED"
        except Exception as exc:
            logging.warning(json.dumps(dict(event="search_failed", error=type(exc).__name__)))
            status = "SEARCH_FAILED"
    rows = []
    seen = {s["url"] for s in exclude}
    contents = {s["excerpt"] for s in exclude}
    for url in dict.fromkeys(urls):
        if url in seen:
            continue
        title = excerpt = ""
        try:
            url, kind, data = await http.fetch(url)
            title, excerpt = await asyncio.to_thread(extract, kind, data, job["topic"])
            if excerpt and excerpt in contents:
                continue
            contents.add(excerpt)
            state = "OK" if len(excerpt) >= 60 else "INSUFFICIENT"
        except Exception as exc:
            logging.warning(json.dumps(dict(event="source_failed", error=type(exc).__name__)))
            state = "FAILED"
        if url not in seen:
            seen.add(url)
            rows.append(dict(url=url, title=title or url, excerpt=excerpt, fetched=now(), status=state))
    return rows, status


async def expand_sources(job, provider):
    # Use only the original topic. Never turn model output into a search or fetch.
    options = job["options"]
    language = options["language"].lower()
    alternate = "en" if language.startswith(("vi", "tiếng việt")) else "vi"
    query = dict(job, options=dict(options, language=alternate, urls=[]))
    return await research(query, provider, exclude=job["sources"])
