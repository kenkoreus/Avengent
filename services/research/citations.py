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


def match_quotes(records, facts):
    """Return URLs with verbatim support. This does not validate paraphrases or truth."""
    sources = {s["url"]: s["excerpt"] for s in records if s["status"] == "OK"}
    cited = set()
    for i, fact in enumerate(facts):
        url, quote = fact["url"], fact["quote"]
        if url not in sources:
            raise ValidationError(f"$.facts[{i}].url", "unknown_source")
        if len(quote.strip()) < 20 or quote not in sources.get(url, ""):
            raise ValidationError(f"$.facts[{i}].quote", "unsupported_quote")
        cited.add(url)
    return cited
