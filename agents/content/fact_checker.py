import re

from core.exceptions import ValidationError


def check_links(value, cited, path="$"):
    # Scan validated strings directly. Serialized JSON escapes line breaks.
    if isinstance(value, dict):
        for key, item in value.items():
            check_links(item, cited, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            check_links(item, cited, f"{path}[{index}]")
    elif isinstance(value, str):
        for link in re.findall(r'https?://[^\s"<>]+', value, re.I):
            if link not in cited:
                raise ValidationError(path, "unknown_link")


def verify_sources(job, brief):
    sources = {s["url"]: s["excerpt"] for s in job["sources"] if s["status"] == "OK"}
    cited = set()
    for i, fact in enumerate(brief["facts"]):
        url, quote = fact["url"], fact["quote"]
        if url not in sources:
            raise ValidationError(f"$.facts[{i}].url", "unknown_source")
        if len(quote.strip()) < 20 or quote not in sources.get(url, ""):
            raise ValidationError(f"$.facts[{i}].quote", "unsupported_quote")
        cited.add(url)
    for i, scene in enumerate(brief["scenes"]):
        for j, citation in enumerate(scene["citations"]):
            if citation not in cited:
                raise ValidationError(f"$.scenes[{i}].citations[{j}]", "unsupported_citation")
    check_links(brief, cited)
    return cited
