"""Source collection and optional search provider."""

import asyncio
import json
import logging
import re
from typing import Protocol

from yarl import URL

from core.exceptions import InvalidAction
from core.state import now
from services.research import http
from services.research.evidence import publisher
from services.research.extract import extract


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


class Crossref:
    """Opt-in DOI discovery. Metadata alone is never cited."""

    name = "CROSSREF"

    async def find(self, topic, language):
        query = URL("https://api.crossref.org/works").with_query(
            {"query.bibliographic": topic[:200], "rows": 4, "select": "DOI"}
        )
        _, _, body = await http.fetch(str(query))
        results = []
        for item in json.loads(body)["message"]["items"][:4]:
            doi = item.get("DOI")
            if isinstance(doi, str) and re.fullmatch(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+", doi):
                results.append("https://doi.org/" + doi)
        return results


def references(raw):
    try:
        urls = list(dict.fromkeys(str(http.checked(u)) for u in raw.split()))
        if len(urls) <= 3:
            return urls
    except (ValueError, TypeError, UnicodeError):
        pass
    raise InvalidAction("Tối đa 3 URL HTTP(S) công khai, cách nhau bằng dấu cách.")


def select_sources(discovered, existing):
    """Prefer new hosts within the two-URL budget. Host diversity is only a proxy."""
    used = {publisher(url) for url in existing}
    candidates = []
    for raw in discovered[:10]:
        try:
            url = http.checked(raw)
        except (ValueError, TypeError, UnicodeError):
            continue
        if str(url) not in existing and url not in candidates:
            candidates.append(url)
    selected = []
    while candidates and len(selected) < 2:
        url = next((u for u in candidates if publisher(str(u)) not in used), candidates[0])
        candidates.remove(url)
        used.add(publisher(str(url)))
        selected.append(str(url))
    return selected


async def research(job, provider, *, exclude=()):
    options = job["options"]
    return await collect_sources(
        topic=job["topic"],
        language=options.get("language", "vi"),
        urls=options["urls"],
        provider=provider,
        exclude=exclude,
        offset=job.get("attempts", 0) if job.get("phase") == "RESEARCHING" else 0,
    )


async def collect_sources(*, topic: str, language: str, urls=(), provider=None, exclude=(), offset: int = 0):
    """Collect public excerpts without a workflow job, storage or delivery dependency."""
    urls = list(urls)
    status = "DISABLED"
    providers = provider if isinstance(provider, tuple) else (provider,) if provider else ()
    candidates = []
    completed = []
    for engine in providers:
        try:
            discovered = await engine.find(topic, language)
            candidates.extend(discovered[:4])
            completed.append(engine.name)
        except Exception as exc:
            logging.warning(
                json.dumps(dict(event="search_failed", provider=engine.name, error=type(exc).__name__))
            )
    if providers:
        status = "_".join(completed) + "_COMPLETED" if completed else "SEARCH_FAILED"
        if completed and len(completed) != len(providers):
            status += "_PARTIAL"
        # Rotate search results on a new research attempt, keeping supplied URLs fixed.
        if candidates and offset:
            offset %= len(candidates)
            candidates = candidates[offset:] + candidates[:offset]
        urls.extend(select_sources(candidates, urls + [s["url"] for s in exclude]))
    rows = []
    seen = {s["url"] for s in exclude}
    contents = {s["excerpt"] for s in exclude}
    for url in dict.fromkeys(urls):
        if url in seen:
            continue
        title = excerpt = ""
        metadata = {}
        try:
            url, kind, data = await http.fetch(url)
            title, excerpt = await asyncio.to_thread(extract, kind, data, topic, metadata)
            if excerpt and excerpt in contents:
                continue
            contents.add(excerpt)
            state = "OK" if len(excerpt) >= 60 else "INSUFFICIENT"
        except http.SourceTooLarge:
            state = "TOO_LARGE"
        except Exception as exc:
            logging.warning(json.dumps(dict(event="source_failed", error=type(exc).__name__)))
            state = "FAILED"
        if url not in seen:
            seen.add(url)
            rows.append(
                dict(url=url, title=title or url, excerpt=excerpt, fetched=now(), status=state, **metadata)
            )
    return rows, status


async def expand_sources(job, provider):
    # Use only the original topic. Never turn model output into a search or fetch.
    options = job["options"]
    language = options["language"].lower()
    alternate = "en" if language.startswith(("vi", "tiếng việt")) else "vi"
    query = dict(job, options=dict(options, language=alternate, urls=[]))
    return await research(query, provider, exclude=job["sources"])
