import re
from datetime import date
from html.parser import HTMLParser


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden = 0
        self.metadata = {}
        self.title = []
        self.parts = []
        self.in_title = False
        self.primary = []
        self.depth = 0

    def handle_starttag(self, tag, attrs):
        if tag == "meta" and not self.hidden:
            fields = dict(attrs)
            key = (fields.get("name") or fields.get("property") or "").casefold()
            value = " ".join((fields.get("content") or "").split())
            if key in {"article:published_time", "citation_publication_date", "datepublished"}:
                try:
                    stamp = date.fromisoformat(re.split("[T ]", value)[0].replace("/", "-"))
                except ValueError:
                    return
                self.metadata.setdefault("published", stamp.isoformat())
            elif value and key in {"author", "citation_author", "og:site_name", "citation_publisher"}:
                field = "author" if "author" in key else "publisher_name"
                self.metadata.setdefault(field, value[:120])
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


def extract(kind, data, topic, metadata=None):
    parser = Text()
    if kind == "text/html":
        parser.feed(data)
        parser.close()
        if metadata is not None:
            metadata.update(parser.metadata)
        primary = " ".join(parser.primary)
        data = primary if len(primary.strip()) >= 60 else " ".join(parser.parts)
    text = " ".join(data.split())
    # A quote may not bridge two unrelated passages.
    words = set(re.findall(r"\w+", topic.casefold()))

    def relevance(block):
        return len(words.intersection(re.findall(r"\w+", block.casefold())))

    windows = (text[i : i + 1100] for i in range(0, max(1, len(text) - 550), 550))
    return " ".join(parser.title)[:180], max(windows, key=relevance)
