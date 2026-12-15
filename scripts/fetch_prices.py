#!/usr/bin/env python3
"""
Fetches the latest PSX share prices and previous close (LDCP) from
https://dps.psx.com.pk/company/<SYMBOL> for symbols listed in tickers.txt
and writes them to a JSON file for the dashboard to read.

  python3 scripts/fetch_prices.py OUTPUT.json [tickers.txt]
"""
import datetime
import json
import re
import sys
import time
import urllib.error
import urllib.request
from html.parser import HTMLParser

BASE = "https://dps.psx.com.pk"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}
SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,14}$")
NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")


def http_get(url, retries=3, timeout=25):
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError("could not fetch %s (%s)" % (url, last))


def parse_number(text):
    if text is None:
        return None
    s = str(text).replace(",", "")
    m = NUM_RE.search(s)
    if not m:
        return None
    try:
        return float(m.group(0))
    except ValueError:
        return None


def extract_ldcp_fallback(html_text):
    """Fallback regex to extract LDCP / Previous Close if label/value pair is present."""
    patterns = [
        r"(?:LDCP|Previous\s*Close)[^0-9\-]{0,80}(-?\d[\d,]*(?:\.\d+)?)",
        r"data-ldcp[\"']?\s*[:=]\s*[\"']?(-?\d[\d,]*(?:\.\d+)?)",
    ]
    for pat in patterns:
        m = re.search(pat, html_text, re.IGNORECASE)
        if m:
            val = parse_number(m.group(1))
            if val is not None and val > 0:
                return val
    return None


class CompanyQuoteParser(HTMLParser):
    """Extracts quote__close, quote__name, quote__sector, and LDCP from /company/<SYMBOL>."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._stack = []
        self._capture_cls = None
        self._buf = []
        self._capture_ldcp_next = False
        self._saw_ldcp_label = False
        self.close_text = None
        self.name_text = None
        self.sector_text = None
        self.ldcp_text = None

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        cls = attrs_dict.get("class", "") or ""
        self._stack.append((tag, cls))

        for target in ("quote__close", "quote__name", "quote__sector", "quote__ldcp"):
            if re.search(r"\b" + re.escape(target) + r"\b", cls) and self._capture_cls is None:
                self._capture_cls = target
                self._buf = []
                return

        if self._saw_ldcp_label and self._capture_cls is None and self.ldcp_text is None:
            self._capture_ldcp_next = True
            self._buf = []

    def handle_data(self, data):
        if self._capture_cls is not None or self._capture_ldcp_next:
            self._buf.append(data)

        if self.ldcp_text is None:
            cleaned = re.sub(r"\s+", " ", data or "").strip()
            if re.fullmatch(r"(?:LDCP|Previous\s*Close):?", cleaned, re.IGNORECASE):
                self._saw_ldcp_label = True

    def handle_endtag(self, tag):
        if not self._stack:
            return
        _, top_cls = self._stack.pop()

        if self._capture_cls and re.search(r"\b" + re.escape(self._capture_cls) + r"\b", top_cls):
            val = re.sub(r"\s+", " ", "".join(self._buf)).strip()
            if self._capture_cls == "quote__close" and not self.close_text:
                self.close_text = val
            elif self._capture_cls == "quote__name" and not self.name_text:
                self.name_text = val
            elif self._capture_cls == "quote__sector" and not self.sector_text:
                self.sector_text = val
            elif self._capture_cls == "quote__ldcp" and not self.ldcp_text:
                self.ldcp_text = val
            self._capture_cls = None
            self._buf = []
        elif self._capture_ldcp_next:
            val = re.sub(r"\s+", " ", "".join(self._buf)).strip()
            if parse_number(val) is not None and not self.ldcp_text:
                self.ldcp_text = val
                self._saw_ldcp_label = False
            self._capture_ldcp_next = False
            self._buf = []


def fetch_company_quote(symbol):
    url = "%s/company/%s" % (BASE, symbol)
    html = http_get(url, retries=2, timeout=20)
    parser = CompanyQuoteParser()
    parser.feed(html)
    price = parse_number(parser.close_text)
    if price is None or price <= 0:
        return None

    ldcp = parse_number(parser.ldcp_text)
    if ldcp is None or ldcp <= 0:
        ldcp = extract_ldcp_fallback(html)

    entry = {
        "price": round(price, 4),
        "basis": "close",
    }
    if ldcp is not None and ldcp > 0:
        entry["ldcp"] = round(ldcp, 4)
    if parser.name_text:
        entry["name"] = parser.name_text
    if parser.sector_text:
        entry["sector"] = parser.sector_text
    return entry


def read_tickers(path):
    if not path:
        return []
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        s = line.split("#")[0].strip().upper()
        if s and SYMBOL_RE.match(s):
            out.append(s)
    return out


def main(argv):
    if len(argv) < 2:
        print("usage: fetch_prices.py OUTPUT.json [tickers.txt]")
        return 2
    out_path = argv[1]
    ticker_path = argv[2] if len(argv) > 2 else "tickers.txt"
    tickers = read_tickers(ticker_path)

    if not tickers:
        print("ERROR: no valid tickers found in %s" % ticker_path)
        return 1

    prices = {}
    for sym in tickers:
        try:
            got = fetch_company_quote(sym)
        except Exception as e:
            print("%s: fetch error (%s)" % (sym, e))
            got = None
        print("%s: %s (ldcp=%s)" % (
            sym,
            got["price"] if got else "no price found",
            got.get("ldcp") if got else None,
        ))
        if got:
            prices[sym] = got
        time.sleep(0.35)

    if not prices:
        print("ERROR: could not fetch prices for any symbol in tickers.txt")
        return 1

    result = {
        "updated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "PSX Data Portal (dps.psx.com.pk) - delayed about 5 minutes",
        "count": len(prices),
        "prices": prices,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, separators=(",", ":"), sort_keys=True)
    print("wrote %s (%d prices)" % (out_path, len(prices)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
