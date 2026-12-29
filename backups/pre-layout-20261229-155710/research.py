"""Bounded public text retrieval. Resolve once per hop and pin the connector."""
import asyncio
import ipaddress
import json
import logging
import re
import socket
from html.parser import HTMLParser
from typing import Protocol

import aiohttp
from yarl import URL

from storage import now, InvalidAction


def public(address):
    ip = ipaddress.ip_address(address)
    if (ip.version != 4 or not ip.is_global or ip.is_multicast or ip.is_reserved
            or ip in ipaddress.ip_network("192.0.0.0/24")):
        raise ValueError("Non-public IPv4")
    return str(ip)


def checked(raw):
    if len(raw) > 2048 or re.search(r"[\s\\\x00-\x1f]", raw):
        raise ValueError("URL")
    url = URL(raw).with_fragment(None)
    host = url.raw_host or ""
    if (url.scheme not in ("http", "https") or url.raw_user is not None or url.raw_password is not None
            or url.port != (443 if url.scheme == "https" else 80)
            or not re.fullmatch(r"[a-z0-9.-]+", host) or "." not in host
            or host.rstrip(".") == "localhost"
            or host.rstrip(".").endswith((".localhost", ".local", ".internal"))):
        raise ValueError("URL")
    try:
        socket.inet_aton(host)
    except OSError:
        if not host.rstrip(".").split(".")[-1].isalpha():
            raise ValueError("Host")
    else:
        public(host)
    return url


class Pinned(aiohttp.abc.AbstractResolver):
    async def resolve(self, host, port=0, family=socket.AF_INET):
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, family=socket.AF_INET,
                                                           type=socket.SOCK_STREAM)
        return [dict(hostname=host, host=public(addr[0]), port=port, family=socket.AF_INET,
                     proto=proto, flags=socket.AI_NUMERICHOST) for _, _, proto, _, addr in infos]

    async def close(self):
        pass


async def fetch(raw, limit=768_000, redirects=2):
    url = checked(raw)
    connector = aiohttp.TCPConnector(resolver=Pinned(), family=socket.AF_INET, force_close=True)
    async with asyncio.timeout(10), aiohttp.ClientSession(
        connector=connector, auto_decompress=False, cookie_jar=aiohttp.DummyCookieJar(),
        headers={"Accept-Encoding": "identity", "User-Agent": "Avengent/2.0 (local video research; Python aiohttp)"}
    ) as session:
        for _ in range(redirects + 1):
            async with session.get(url, allow_redirects=False) as response:
                if response.status in (301, 302, 303, 307, 308):
                    url = checked(str(url.join(URL(response.headers["Location"]))))
                    continue
                if response.status != 200 or response.headers.get("Content-Encoding", "identity") != "identity":
                    logging.warning(json.dumps(dict(event="research_http_failed", http=response.status)))
                    raise ValueError("HTTP")
                if response.content_type not in ("text/html", "text/plain", "text/markdown", "application/json"):
                    raise ValueError("Type")
                body = bytearray()
                async for chunk in response.content.iter_chunked(8192):
                    body.extend(chunk)
                    if len(body) > limit:
                        logging.warning(json.dumps(dict(event="research_size_limit", limit=limit)))
                        raise ValueError("Size")
                return str(url), response.content_type, body.decode("utf-8-sig")
    raise ValueError("Redirects")


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden = 0
        self.title = []
        self.parts = []
        self.in_title = False
        self.primary = []
        self.depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("main", "article"):
            self.depth += 1
        if tag in ("script", "style", "noscript", "svg", "nav", "footer"):
            self.hidden += 1
        if tag == "title":
            self.in_title = True

    def handle_endtag(self, tag):
        if tag in ("main", "article"):
            self.depth = max(0, self.depth - 1)
        if tag in ("script", "style", "noscript", "svg", "nav", "footer"):
            self.hidden = max(0, self.hidden - 1)
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if not self.hidden:
            (self.title if self.in_title else self.parts).append(data)
            if self.depth and not self.in_title:
                self.primary.append(data)


def extract(kind, data, topic):
    parser = Text()
    if kind == "text/html":
        parser.feed(data)
        parser.close()
        primary = " ".join(parser.primary)
        data = primary if len(primary.strip()) >= 60 else " ".join(parser.parts)
    text = " ".join(data.split())
    # A quote may not bridge two unrelated passages.
    words = set(re.findall(r"\w+", topic.casefold()))
    def relevance(block):
        return len(words.intersection(re.findall(r"\w+", block.casefold())))
    windows = (text[i:i+1100] for i in range(0, max(1, len(text)-550), 550))
    return " ".join(parser.title)[:180], max(windows, key=relevance)


class Search(Protocol):
    name: str
    async def find(self, topic: str, language: str) -> list[str]: ...


class Wikipedia:
    name = "WIKIPEDIA"

    async def find(self, topic, language):
        lang = "vi" if language.lower().startswith(("vi", "tiếng việt")) else "en"
        root = f"https://{lang}.wikipedia.org"
        query = URL(root + "/w/api.php").with_query(action="query", list="search", format="json",
                                                    srsearch=topic[:200], srlimit=2)
        _, _, body = await fetch(str(query))
        return [f"{root}/?curid={int(item['pageid'])}" for item in json.loads(body)["query"]["search"][:2]]


def references(raw):
    try:
        urls = list(dict.fromkeys(str(checked(u)) for u in raw.split()))
        if len(urls) <= 3:
            return urls
    except (ValueError, TypeError, UnicodeError):
        pass
    raise InvalidAction("Tối đa 3 URL HTTP(S) công khai, cách nhau bằng dấu cách.")


async def attachment_text(file):
    if not file:
        return ""
    if (not file.filename.lower().endswith((".txt", ".md")) or file.size > 16384
            or URL(file.url).raw_host != "cdn.discordapp.com" or not file.url.startswith("https://")):
        raise InvalidAction("Chỉ nhận .txt hoặc .md UTF-8 tối đa 16 KiB.")
    try:
        _, kind, text = await fetch(file.url, 16384, 0)
        if kind in ("text/plain", "text/markdown") and "\x00" not in text:
            return text
    except Exception:
        pass
    raise InvalidAction("Không thể đọc tệp văn bản.")


async def research(job, provider, *, exclude=()):
    options = job["options"]
    urls = list(options["urls"])
    status = "DISABLED"
    if provider:
        try:
            discovered = await provider.find(job["topic"], options["language"])
            urls.extend(str(checked(url)) for url in discovered[:2])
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
            url, kind, data = await fetch(url)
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

