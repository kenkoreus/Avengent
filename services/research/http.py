"""Public HTTP retrieval with address pinning and per-hop validation."""

import asyncio
import ipaddress
import json
import logging
import os
import re
import socket

import aiohttp
from yarl import URL


def public(address):
    ip = ipaddress.ip_address(address)
    if (
        ip.version != 4
        or not ip.is_global
        or ip.is_multicast
        or ip.is_reserved
        or ip in ipaddress.ip_network("192.0.0.0/24")
    ):
        raise ValueError("Non-public IPv4")
    return str(ip)


def checked(raw):
    if len(raw) > 2048 or re.search(r"[\s\\\x00-\x1f]", raw):
        raise ValueError("URL")
    url = URL(raw).with_fragment(None)
    host = url.raw_host or ""
    if (
        url.scheme not in ("http", "https")
        or url.raw_user is not None
        or url.raw_password is not None
        or url.port != (443 if url.scheme == "https" else 80)
        or not re.fullmatch(r"[a-z0-9.-]+", host)
        or "." not in host
        or host.rstrip(".") == "localhost"
        or host.rstrip(".").endswith((".localhost", ".local", ".internal"))
    ):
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
        infos = await asyncio.get_running_loop().getaddrinfo(
            host, port, family=socket.AF_INET, type=socket.SOCK_STREAM
        )
        return [
            dict(
                hostname=host,
                host=public(addr[0]),
                port=port,
                family=socket.AF_INET,
                proto=proto,
                flags=socket.AI_NUMERICHOST,
            )
            for _, _, proto, _, addr in infos
        ]

    async def close(self):
        pass


def user_agent(url):
    contact = os.getenv("WIKI_CONTACT", "").strip()
    host = (url.raw_host or "").rstrip(".")
    if (host == "wikipedia.org" or host.endswith(".wikipedia.org")) and re.fullmatch(
        r"(?:[A-Za-z0-9_.+-]{1,64}@[A-Za-z0-9.-]{1,128}\.[A-Za-z]{2,24}|https://[A-Za-z0-9.-]+/[A-Za-z0-9_./:-]{0,120})",
        contact,
    ):
        return f"AvengentBot/2.8 (Contact: {contact}) Python/aiohttp"
    return "Avengent/2.0 (local video research; Python aiohttp)"


async def fetch(raw, limit=768_000, redirects=2):
    url = checked(raw)
    connector = aiohttp.TCPConnector(resolver=Pinned(), family=socket.AF_INET, force_close=True)
    async with (
        asyncio.timeout(10),
        aiohttp.ClientSession(
            connector=connector,
            auto_decompress=False,
            cookie_jar=aiohttp.DummyCookieJar(),
            headers={
                "Accept-Encoding": "identity",
            },
        ) as session,
    ):
        for _ in range(redirects + 1):
            async with session.get(
                url, allow_redirects=False, headers={"User-Agent": user_agent(url)}
            ) as response:
                if response.status in (301, 302, 303, 307, 308):
                    url = checked(str(url.join(URL(response.headers["Location"]))))
                    continue
                if (
                    response.status != 200
                    or response.headers.get("Content-Encoding", "identity") != "identity"
                ):
                    logging.warning(json.dumps(dict(event="research_http_failed", http=response.status)))
                    raise ValueError("HTTP")
                if response.content_type not in (
                    "text/html",
                    "text/plain",
                    "text/markdown",
                    "application/json",
                ):
                    raise ValueError("Type")
                body = bytearray()
                async for chunk in response.content.iter_chunked(8192):
                    body.extend(chunk)
                    if len(body) > limit:
                        logging.warning(json.dumps(dict(event="research_size_limit", limit=limit)))
                        raise ValueError("Size")
                return str(url), response.content_type, body.decode("utf-8-sig")
    raise ValueError("Redirects")
