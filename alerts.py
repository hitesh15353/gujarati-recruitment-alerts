"""Local Gujarati digest for recruitment notices from official RSS/Atom feeds."""
import argparse
import json
import re
import sys
import tempfile
import unicodedata
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree as ET

MAX_BYTES = 2_000_000
DEMO_XML = """<rss version="2.0"><channel><title>નમૂનો</title>
<item><title>નમૂનો: ગ્રામ વિકાસ સહાયકની ભરતી</title>
<link>https://ojas.gujarat.gov.in/?example=1</link></item>
<item><title>નમૂનો: ગ્રામ વિકાસ સહાયકની ભરતી</title>
<link>https://ojas.gujarat.gov.in/?example=1&amp;utm_source=demo</link></item>
</channel></rss>"""
DEMO_SOURCE = {"name": "નમૂનો (વાસ્તવિક જાહેરાત નથી)", "feed": "https://ojas.gujarat.gov.in/",
               "keywords": ["ભરતી"]}


def trusted_url(url):
    p = urlsplit(url)
    host = (p.hostname or "").lower()
    if (p.scheme != "https" or p.username is not None or p.password is not None
            or p.port not in (None, 443)
            or not (host.endswith(".gov.in") or host.endswith(".nic.in"))):
        raise ValueError("Only HTTPS links on official gov.in or nic.in subdomains are allowed")
    return p


def canonical(url):
    p = trusted_url(url)
    pairs = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
             if not k.lower().startswith("utm_")]
    return urlunsplit(("https", p.hostname, p.path or "/", urlencode(pairs), ""))


class OfficialRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        trusted_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


UPSC_URL = "https://www.upsc.gov.in/advertisements/"
AHMEDABAD_URL = "https://ahmedabad.nic.in/notice_category/recruitment/"
HTML_SOURCES = {"upsc": UPSC_URL, "ahmedabad": AHMEDABAD_URL}


class NoticeRows(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self.row = self.cell = None
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif tag in {"td", "th"} and self.row is not None:
            self.cell, self.hrefs = [], []
        elif tag == "a" and self.cell is not None:
            self.hrefs.append(dict(attrs).get("href") or "")

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in {"td", "th"} and self.cell is not None:
            self.row.append((clean("".join(self.cell)), self.hrefs))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = self.cell = None


def parse_listing(data, source, base):
    if len(data) > MAX_BYTES:
        raise ValueError("Listing exceeds the size limit")
    kind = source["format"]
    expected = HTML_SOURCES[kind]
    if canonical(source["feed"]) != expected or canonical(base) != expected:
        raise ValueError("Official listings must use the exact supported URL")
    html = data.decode("utf-8-sig")
    parser = NoticeRows()
    parser.feed(html)
    notices = []
    valid_header = False
    for row in parser.rows:
        if not row:
            continue
        if kind == "upsc":
            if [c[0] for c in row[:2]] == ["Advertisement Number", "Date of Upload"]:
                valid_header = True
                continue
            if not valid_header or not re.fullmatch(r"Advertisement No\.\s*[-–].+", row[0][0]):
                continue
            title = row[0][0]
            notices.append({"title": title, "source": source["name"], "url": expected,
                            "key": f"{expected}::{title}",
                            "published": row[1][0] if len(row) > 1 else ""})
        else:
            if [c[0].casefold() for c in row[:2]] == ["title", "description"]:
                valid_header = True
                continue
            if valid_header and row[0][0]:
                title = row[0][0]
                links = [a for _, hrefs in row for a in hrefs]
                url = expected
                for link in links:
                    try:
                        candidate = canonical(urljoin(expected, link))
                        if candidate != expected:
                            url = candidate
                            break
                    except ValueError:
                        continue
                notices.append({"title": title, "source": source["name"], "url": url,
                                "key": url if url != expected else f"{expected}::{title}"})
    if not valid_header and not (kind == "ahmedabad" and
            "Sorry, no notice matched this category." in html and re.search(r"<h1[^>]*>\s*Recruitment\s*</h1>", html, re.I)):
        raise ValueError("Official recruitment listing format not recognized")
    return notices


def fetch(url):
    trusted_url(url)
    client = build_opener(OfficialRedirects())
    request = Request(url, headers={"User-Agent": "GujaratiRecruitmentAlerts/0.1",
                                     "Accept": "application/atom+xml, application/rss+xml, application/xml, text/html"})
    with client.open(request, timeout=15) as result:
        return result.read(MAX_BYTES + 1), result.geturl()


def clean(text):
    return " ".join(unicodedata.normalize("NFC", unescape(text or "")).split())


def parse_feed(data, source, base=None):
    if len(data) > MAX_BYTES:
        raise ValueError("Feed exceeds the size limit")
    xml = data.decode("utf-8-sig")
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)", xml, re.I):
        raise ValueError("XML declarations for DTDs/entities are not supported")
    root = ET.fromstring(xml)
    tag = root.tag.rsplit("}", 1)[-1]
    if tag == "rss":
        entries = root.findall("./channel/item")
        if root.find("channel") is None:
            raise ValueError("Invalid RSS feed: no channel")
    elif tag == "feed":
        entries = root.findall("./{*}entry")
    else:
        raise ValueError("Expected an RSS or Atom feed, not a web page")
    keywords = [clean(k).casefold() for k in source.get("keywords", []) if clean(k)]
    notices = []
    for entry in entries:
        title = clean(entry.findtext("{*}title"))
        if not title or (keywords and not any(k in title.casefold() for k in keywords)):
            continue
        for link in entry.findall("{*}link"):
            if link.get("rel", "alternate") != "alternate":
                continue
            href = clean(link.get("href") or link.text)
            if not href:
                continue
            try:
                url = canonical(urljoin(base or source["feed"], href))
            except ValueError:
                continue
            notices.append({"title": title, "url": url, "source": source["name"]})
            break
    return notices


def collect(sources, seen, fetcher=fetch):
    notices, failures = [], []
    for source in sources:
        try:
            raw, base = fetcher(source["feed"])
            items = (parse_listing(raw, source, base) if source.get("format") in HTML_SOURCES
                     else parse_feed(raw, source, base))
            for notice in items:
                key = notice.get("key", notice["url"])
                if key not in seen:
                    seen.add(key)
                    notices.append(notice)
        except (ValueError, OSError, ET.ParseError) as exc:
            failures.append(f'{source["name"]}: {exc}')
    return notices, failures


def digest(notices, failures=(), demo=False):
    lines = ["ગુજરાત ભરતી સૂચનાઓ" + (" • નમૂનો" if demo else ""), ""]
    for i, item in enumerate(notices, 1):
        lines += [f'{i}. {item["title"]}', f'   સ્રોત: {item["source"]}']
        if item.get("published"):
            lines.append(f'   પ્રકાશન તારીખ: {item["published"]}')
        lines += [f'   {item["url"]}', ""]
    if not notices:
        lines += ["ચકાસેલા સ્રોતોમાં નવી સૂચના મળી નથી." if not failures
                  else "નવી સૂચના ચકાસી શકાઈ નથી.", ""]
    if failures:
        lines += [f"ચેતવણી: {len(failures)} સ્રોત ચકાસી શકાયા નથી.", ""]
    lines.append("અરજી કરતાં પહેલાં સત્તાવાર જાહેરાતમાં તારીખ અને લાયકાત ચકાસો.")
    return "\n".join(lines)


def save_state(path, seen):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8",
                                         delete=False) as target:
            tmp = Path(target.name)
            json.dump(sorted(seen), target, ensure_ascii=False, indent=2)
        tmp.replace(path)
    finally:
        if tmp and tmp.exists():
            tmp.unlink()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--demo", action="store_true", help="Run offline using sample notices")
    cli.add_argument("--sources", type=Path, help="JSON file listing official feeds")
    cli.add_argument("--state", type=Path, default=Path(".alert-state.json"))
    cli.add_argument("--dry-run", action="store_true", help="Do not mark notices as seen")
    args = cli.parse_args()
    if args.demo:
        notices, failures = collect([DEMO_SOURCE], set(),
                                    lambda _: (DEMO_XML.encode(), DEMO_SOURCE["feed"]))
        print(digest(notices, failures, demo=True))
        return 0
    if args.sources is None:
        cli.error("choose --demo or provide --sources")
    try:
        sources = json.loads(args.sources.read_text(encoding="utf-8"))
        if not isinstance(sources, list) or not sources:
            raise ValueError("provide at least one official feed")
        for source in sources:
            if not isinstance(source, dict) or not all(
                isinstance(source.get(k), str) and source[k].strip() for k in ("name", "feed")
            ) or not isinstance(source.get("keywords", []), list) or any(
                not isinstance(k, str) for k in source.get("keywords", [])
            ):
                raise ValueError("each source needs name, feed, and optionally a list of keywords")
            trusted_url(source["feed"])
            kind = source.get("format", "feed")
            if not isinstance(kind, str) or kind not in {"feed", *HTML_SOURCES}:
                raise ValueError("unsupported source format")
            if kind in HTML_SOURCES and canonical(source["feed"]) != HTML_SOURCES[kind]:
                raise ValueError("listing adapters require the exact supported URL")
        previous = json.loads(args.state.read_text(encoding="utf-8")) if args.state.exists() else []
        if not isinstance(previous, list) or any(not isinstance(url, str) for url in previous):
            raise ValueError("invalid state file")
        seen = set(previous)
        notices, failures = collect(sources, seen)
        print(digest(notices, failures))
        for failure in failures:
            print(failure, file=sys.stderr)
        if notices and not args.dry_run:
            save_state(args.state, seen)
        return 1 if failures else 0
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
