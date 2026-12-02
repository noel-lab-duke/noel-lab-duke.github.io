#!/usr/bin/env python3
"""Build _data/publications.json from ORCID, Scholars@Duke, Google Scholar and friends.

    python scripts/update_publications.py            # fetch everything, write outputs
    python scripts/update_publications.py --offline  # rebuild from publications/cache only

Configuration: publications/sources.yml (where to look) and publications/overrides.yml
(hand fixes). Outputs: _data/publications.json (read by the site) and
publications/report.md (what was found, merged, skipped and why).

How duplicates are found. Two records are the same paper if any of these hold:
  * they share a DOI or an arXiv id;
  * arXiv says the preprint was published under that DOI, or Crossref says the journal
    article has that arXiv preprint;
  * their titles are near-identical (after removing case, accents, markup and
    punctuation), they share an author surname and their years are within 3;
  * overrides.yml says so.
Each group is then merged into one entry: the journal version's title, venue and DOI
win, the arXiv id and abstract are kept, and the fullest author list is used.

Only "listed" sources (ORCID, Scholars@Duke, Google Scholar, overrides `add`) can put a
paper on the site. "Helper" sources (OpenAlex, arXiv, Crossref) add links and metadata;
a paper only they know about is reported as a candidate.

Every network response is cached in publications/cache/. If a source is down, the last
good copy is used, so the site never loses papers because an API hiccupped.
Needs Python 3.9+ and PyYAML.
"""

from __future__ import annotations

import argparse
import datetime as dt
import difflib
import html
import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
PUB_DIR = ROOT / "publications"
CACHE = PUB_DIR / "cache"
OUT_JSON = ROOT / "_data" / "publications.json"
PERSONAL_JSON = ROOT / "_data" / "personal_publications.json"
REPORT = PUB_DIR / "report.md"

UA = "noel-lab-website-publication-updater/1.0 (GitHub Actions; static site)"
LISTED = {"orcid", "scholars_duke", "google_scholar", "manual"}
SOURCE_LABELS = {
    "orcid": "ORCID",
    "scholars_duke": "Scholars@Duke",
    "google_scholar": "Google Scholar",
    "openalex": "OpenAlex",
    "arxiv": "arXiv",
    "crossref": "Crossref",
    "manual": "overrides.yml",
}
TYPE_RANK = {"journal": 0, "conference": 1, "thesis": 2, "other": 3, "preprint": 4}

log_lines: list[str] = []


def log(msg: str) -> None:
    print(msg, file=sys.stderr)
    log_lines.append(msg)


# ───────────────────────────── networking + cache ──────────────────────────────


def http_get(url: str, accept: str = "application/json", retries: int = 3) -> bytes:
    headers = {"User-Agent": UA, "Accept": accept}
    mailto = os.environ.get("CROSSREF_MAILTO")
    if mailto and "api.crossref.org" in url:
        headers["User-Agent"] += f" mailto:{mailto}"
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001 - report and retry anything
            last = e
            if getattr(e, "code", None) == 404:
                break
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"GET {url} failed: {last}")


def get_json(url: str):
    return json.loads(http_get(url).decode("utf-8"))


def cache_path(name: str) -> Path:
    return CACHE / f"{name}.json"


def load_cache(name: str, default=None):
    p = cache_path(name)
    if p.exists():
        return json.loads(p.read_text())
    return default


def save_cache(name: str, data) -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    cache_path(name).write_text(json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True) + "\n")


def with_cache(name: str, fetch, offline: bool, status: dict):
    """Run fetch(); cache on success, fall back to the cache on failure."""
    if offline:
        data = load_cache(name)
        status[name] = "cached (offline run)" if data is not None else "no cache"
        return data
    try:
        data = fetch()
        save_cache(name, data)
        status[name] = "ok"
        return data
    except Exception as e:  # noqa: BLE001
        data = load_cache(name)
        status[name] = f"FAILED ({e}); " + ("using last good copy" if data is not None else "no cached copy")
        log(f"!! {name}: {e}")
        return data


# ─────────────────────────────── normalization ─────────────────────────────────

TAG_RE = re.compile(r"<[^>]+>")


def clean_text(s) -> str:
    if not s:
        return ""
    s = html.unescape(html.unescape(str(s)))
    s = TAG_RE.sub("", s)
    s = re.sub(r"\$([^$]*)\$", r"\1", s)            # $^{229}$Th -> ^{229}Th
    s = re.sub(r"\\(textit|textbf|emph|mathrm)\{([^}]*)\}", r"\2", s)
    s = s.replace("{", "").replace("}", "")
    s = re.sub(r"\s+", " ", s).strip()
    return s.rstrip(".").strip()


def norm_title(s: str) -> str:
    s = clean_text(s).lower()
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[-‐‑‒–—_/]", " ", s)
    s = re.sub(r"[^a-z0-9 ]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def norm_doi(d) -> str:
    if not d:
        return ""
    d = str(d).strip().lower()
    d = re.sub(r"^(https?://)?(dx\.)?doi\.org/", "", d)
    d = d.removeprefix("doi:").strip()
    return d


ARXIV_RE = re.compile(r"(\d{4}\.\d{4,5})(v\d+)?", re.I)
ARXIV_OLD_RE = re.compile(r"([a-z\-]+(?:\.[A-Z]{2})?/\d{7})(v\d+)?", re.I)


def arxiv_from(*values) -> str:
    for v in values:
        if not v:
            continue
        v = str(v)
        if "arxiv" not in v.lower() and not re.fullmatch(r"\s*\d{4}\.\d{4,5}(v\d+)?\s*", v):
            continue
        m = ARXIV_RE.search(v) or ARXIV_OLD_RE.search(v)
        if m:
            return m.group(1)
    return ""


def doi_is_arxiv(d: str) -> bool:
    return d.startswith("10.48550/arxiv.")


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def initials(given: str) -> str:
    """'Joseph M.' -> 'J. M.', 'JM' -> 'J. M.', 'Gong-Zhuo' -> 'G.-Z.'"""
    given = given.strip().replace(".", ". ")
    parts = [p for p in re.split(r"\s+", given) if p]
    out = []
    for p in parts:
        if re.fullmatch(r"[A-Z]{2,3}", p):          # "JM" from Scholars@Duke / Google Scholar
            out.extend(f"{c}." for c in p)
        elif "-" in p:
            out.append("-".join(f"{q[0]}." for q in p.split("-") if q))
        elif p[0].isalpha():
            out.append(f"{p[0].upper()}.")
    return " ".join(out)


def format_name(raw: str) -> str:
    """Return 'J. M. Ryan' style from 'Ryan, JM', 'Ryan, Joseph M.', 'Joseph M. Ryan', 'JM Ryan'."""
    raw = clean_text(raw).strip(" ,;")
    if not raw:
        return ""
    if "," in raw:
        last, _, given = raw.partition(",")
        last, given = last.strip(), given.strip()
    else:
        toks = raw.split()
        if len(toks) == 1:
            return raw
        # Keep particles with the surname: "van der Waals", "de la Cruz"
        i = len(toks) - 1
        while i > 1 and toks[i - 1].lower() in {"van", "von", "der", "de", "da", "di", "la", "le", "del", "dos"}:
            i -= 1
        given, last = " ".join(toks[:i]), " ".join(toks[i:])
    ini = initials(given)
    return f"{ini} {last}".strip() if ini else last


def surname(name: str) -> str:
    return strip_accents(name.split()[-1]).lower() if name else ""


# ───────────────────────────────── records ─────────────────────────────────────


def record(source, sid, title, authors=None, date="", venue="", doi="", arxiv="", url="",
           rtype="other", abstract="", extra=None) -> dict:
    doi = norm_doi(doi)
    if doi_is_arxiv(doi):
        arxiv = arxiv or arxiv_from(doi)
        doi = ""
    date = (date or "")[:10]
    year = int(date[:4]) if re.match(r"\d{4}", date) else None
    r = {
        "source": source, "sid": str(sid), "title": clean_text(title),
        "authors": [a for a in (format_name(x) for x in (authors or [])) if a],
        "date": date, "year": year, "venue": clean_text(venue), "doi": doi,
        "arxiv": arxiv, "url": url or "", "type": rtype, "abstract": clean_text(abstract),
    }
    if extra:
        r.update(extra)
    return r


def date_from_parts(parts) -> str:
    if not parts or not parts[0] or parts[0][0] is None:
        return ""
    p = list(parts[0]) + [1, 1]
    return f"{int(p[0]):04d}-{int(p[1]):02d}-{int(p[2]):02d}"


# ───────────────────────────────── sources ─────────────────────────────────────


def fetch_orcid(orcid: str):
    base = f"https://pub.orcid.org/v3.0/{orcid}"
    summary = get_json(f"{base}/works")
    putcodes = [str(g["work-summary"][0]["put-code"]) for g in summary.get("group", [])]
    works = []
    for i in range(0, len(putcodes), 50):
        bulk = get_json(f"{base}/works/{','.join(putcodes[i:i + 50])}")
        works.extend(b["work"] for b in bulk.get("bulk", []) if "work" in b)
    return works


def parse_orcid(works) -> list[dict]:
    type_map = {"journal-article": "journal", "preprint": "preprint", "conference-paper": "conference",
                "conference-abstract": "conference-abstract", "dissertation-thesis": "thesis",
                "data-set": "dataset", "dissertation": "thesis"}
    out = []
    for w in works or []:
        title = ((w.get("title") or {}).get("title") or {}).get("value", "")
        ids = {e.get("external-id-type"): e.get("external-id-value")
               for e in ((w.get("external-ids") or {}).get("external-id") or [])}
        pd = w.get("publication-date") or {}
        date = "-".join(x for x in [
            (pd.get("year") or {}).get("value"),
            ((pd.get("month") or {}).get("value") or "01"),
            ((pd.get("day") or {}).get("value") or "01")] if x) if pd.get("year") else ""
        contribs = [((c.get("credit-name") or {}).get("value") or "")
                    for c in ((w.get("contributors") or {}).get("contributor") or [])]
        out.append(record(
            "orcid", w.get("put-code"), title, contribs, date,
            (w.get("journal-title") or {}).get("value", ""),
            ids.get("doi", ""), arxiv_from(ids.get("arxiv"), ids.get("doi")),
            (w.get("url") or {}).get("value", ""),
            type_map.get(w.get("type"), "other"),
            w.get("short-description") or ""))
    return out


def fetch_scholars_duke(uri: str):
    url = ("https://scholars.duke.edu/widgets/api/v0.9/people/publications/all.json?uri="
           + urllib.parse.quote(uri, safe=":/"))
    return get_json(url)


def parse_scholars_duke(items) -> list[dict]:
    out = []
    for it in items or []:
        a = it.get("attributes", {})
        vt = it.get("vivoType", "")
        online = a.get("onlineContent", "")
        arx = arxiv_from(online, a.get("doi"))
        if a.get("publicationSource") == "arxiv" or (arx and not a.get("doi")):
            rtype = "preprint"
        elif "ConferencePaper" in vt:
            rtype = "conference"
        elif "AcademicArticle" in vt:
            rtype = "journal"
        else:
            rtype = "other"
        venue = ""
        m = re.search(r"</a>\.?\s*<i>([^<]+)</i>", a.get("apaCitation", ""))
        if m:
            venue = m.group(1)
        if a.get("volume") and venue:
            venue += f" {a['volume']}"
        authors = [x.strip() for x in (a.get("authorList") or "").split(";") if x.strip()]
        out.append(record("scholars_duke", it.get("uri", ""), it.get("label", ""), authors,
                          (a.get("year") or "")[:10], venue, a.get("doi", ""), arx,
                          online, rtype, a.get("abstract", "")))
    return out


def fetch_google_scholar_serpapi(user_id: str, key: str):
    arts, start = [], 0
    while True:
        q = urllib.parse.urlencode({"engine": "google_scholar_author", "author_id": user_id,
                                    "num": 100, "start": start, "sort": "pubdate", "api_key": key})
        d = get_json(f"https://serpapi.com/search.json?{q}")
        page = d.get("articles", [])
        arts.extend(page)
        if len(page) < 100 or start > 1000:
            return arts
        start += 100


def parse_google_scholar_serpapi(arts) -> list[dict]:
    out = []
    for a in arts or []:
        pub = a.get("publication", "")
        year = str(a.get("year") or "")
        rtype = "preprint" if "arxiv" in pub.lower() else "other"
        authors = [x.strip() for x in (a.get("authors") or "").split(",") if x.strip() and x.strip() != "..."]
        out.append(record("google_scholar", a.get("citation_id", ""), a.get("title", ""), authors,
                          f"{year}-01-01" if year else "", re.sub(r",?\s*\d{4}$", "", pub),
                          "", arxiv_from(pub, a.get("link")), a.get("link", ""), rtype,
                          extra={"date_is_year_only": True}))
    return out


def parse_bibtex(text: str) -> list[dict]:
    """Tiny BibTeX reader, enough for Google Scholar's export."""
    entries = []
    for m in re.finditer(r"@(\w+)\s*\{\s*([^,]*),", text):
        etype, start = m.group(1).lower(), m.end()
        depth, i = 1, start
        while i < len(text) and depth:
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            i += 1
        body = text[start:i - 1]
        fields = {}
        for fm in re.finditer(r"(\w+)\s*=\s*", body):
            j = fm.end()
            if j >= len(body):
                continue
            if body[j] == "{":
                d, k = 1, j + 1
                while k < len(body) and d:
                    d += {"{": 1, "}": -1}.get(body[k], 0)
                    k += 1
                val = body[j + 1:k - 1]
            elif body[j] == '"':
                k = body.find('"', j + 1)
                val = body[j + 1:k]
            else:
                val = re.match(r"[^,\n]*", body[j:]).group(0)
            fields.setdefault(fm.group(1).lower(), val.strip())
        entries.append((etype, m.group(2), fields))
    out = []
    for etype, key, f in entries:
        venue = f.get("journal") or f.get("booktitle") or f.get("school") or f.get("publisher", "")
        if f.get("volume") and venue:
            venue += f" {f['volume']}"
        arx = arxiv_from(f.get("eprint"), f.get("journal"), f.get("url"), f.get("note"))
        rtype = {"article": "journal", "inproceedings": "conference", "phdthesis": "thesis",
                 "mastersthesis": "thesis"}.get(etype, "other")
        if arx and "arxiv" in venue.lower():
            rtype = "preprint"
        authors = [a.strip() for a in re.split(r"\s+and\s+", f.get("author", "")) if a.strip() and a.strip() != "others"]
        year = re.sub(r"\D", "", f.get("year", ""))[:4]
        out.append(record("google_scholar", key, f.get("title", ""), authors,
                          f"{year}-01-01" if year else "", venue, f.get("doi", ""), arx,
                          f.get("url", ""), rtype, extra={"date_is_year_only": True}))
    return out


def fetch_openalex(author_id: str):
    works, cursor = [], "*"
    while cursor:
        q = urllib.parse.urlencode({"filter": f"author.id:{author_id}", "per-page": 200, "cursor": cursor})
        d = get_json(f"https://api.openalex.org/works?{q}")
        works.extend(d.get("results", []))
        cursor = (d.get("meta") or {}).get("next_cursor")
        if not d.get("results"):
            break
    return works


def openalex_abstract(inv) -> str:
    if not inv:
        return ""
    pos = sorted((i, w) for w, idx in inv.items() for i in idx)
    return " ".join(w for _, w in pos)


def parse_openalex(works) -> list[dict]:
    type_map = {"article": "journal", "preprint": "preprint", "dissertation": "thesis",
                "dataset": "dataset", "erratum": "erratum", "paratext": "paratext",
                "peer-review": "peer-review", "retraction": "retraction"}
    out = []
    for w in works or []:
        loc = w.get("primary_location") or {}
        src = loc.get("source") or {}
        t = w.get("type")
        if t == "conference-paper" or (t == "article" and src.get("type") == "conference"):
            rtype = "conference"
        elif t == "conference-abstract" or (t == "article" and "bulletin of the american physical society" in (src.get("display_name") or "").lower()):
            rtype = "conference-abstract"
        else:
            rtype = type_map.get(t, "other")
        arx = ""
        for l in w.get("locations") or []:
            arx = arxiv_from(l.get("landing_page_url"), l.get("pdf_url")) or arx
        arx = arx or arxiv_from(w.get("doi"))
        biblio = w.get("biblio") or {}
        venue = src.get("display_name") or ""
        if venue and biblio.get("volume"):
            venue += f" {biblio['volume']}"
        out.append(record("openalex", w.get("id", ""), w.get("title") or "",
                          [(a.get("author") or {}).get("display_name", "") for a in w.get("authorships") or []],
                          w.get("publication_date") or "", venue, w.get("doi") or "", arx,
                          loc.get("landing_page_url") or "", rtype,
                          openalex_abstract(w.get("abstract_inverted_index"))))
    return out


def fetch_arxiv(ids: list[str], cached: dict) -> dict:
    """arXiv metadata by id; only ids not already cached are requested."""
    data = dict(cached or {})
    todo = [i for i in sorted(set(ids)) if i not in data]
    ns = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom"}
    for i in range(0, len(todo), 50):
        chunk = todo[i:i + 50]
        url = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode(
            {"id_list": ",".join(chunk), "max_results": len(chunk)})
        root = ET.fromstring(http_get(url, accept="application/atom+xml"))
        for e in root.findall("a:entry", ns):
            aid = arxiv_from((e.findtext("a:id", "", ns)))
            if not aid:
                continue
            data[aid] = {
                "title": e.findtext("a:title", "", ns),
                "authors": [a.findtext("a:name", "", ns) for a in e.findall("a:author", ns)],
                "published": e.findtext("a:published", "", ns)[:10],
                "abstract": e.findtext("a:summary", "", ns),
                "doi": e.findtext("x:doi", "", ns),
                "journal_ref": e.findtext("x:journal_ref", "", ns),
            }
        time.sleep(3)  # arXiv asks for one request every 3 seconds
    return data


def parse_arxiv(data: dict) -> list[dict]:
    return [record("arxiv", aid, d["title"], d["authors"], d["published"], "arXiv", "", aid,
                   f"https://arxiv.org/abs/{aid}", "preprint", d["abstract"],
                   extra={"journal_doi": norm_doi(d.get("doi"))})
            for aid, d in (data or {}).items() if d.get("title")]


def fetch_crossref(dois: list[str], cached: dict) -> dict:
    data = dict(cached or {})
    for d in sorted(set(dois)):
        if d in data:
            continue
        try:
            msg = get_json("https://api.crossref.org/works/" + urllib.parse.quote(d, safe=""))["message"]
        except Exception as e:  # noqa: BLE001
            log(f"   crossref: no record for {d} ({e})")
            data[d] = {"missing": True}
            continue
        data[d] = {
            "title": (msg.get("title") or [""])[0],
            "authors": [" ".join(x for x in (a.get("given"), a.get("family")) if x) or a.get("name", "")
                        for a in msg.get("author") or []],
            "container": (msg.get("container-title") or [""])[0],
            "short_container": (msg.get("short-container-title") or [""])[0],
            "volume": msg.get("volume", ""),
            "issue": msg.get("issue", ""),
            "page": msg.get("page", "") or msg.get("article-number", ""),
            "date": date_from_parts((msg.get("published") or msg.get("issued") or {}).get("date-parts")),
            "type": msg.get("type", ""),
            "subtype": msg.get("subtype", ""),
            "preprints": [r.get("id", "") for r in (msg.get("relation") or {}).get("has-preprint", [])],
            "url": msg.get("URL", ""),
        }
        time.sleep(0.2)
    return data


def parse_crossref(data: dict) -> list[dict]:
    out = []
    for doi, d in (data or {}).items():
        if d.get("missing") or not d.get("title"):
            continue
        t = d.get("type")
        rtype = {"journal-article": "journal", "proceedings-article": "conference",
                 "posted-content": "preprint", "dissertation": "thesis"}.get(t, "other")
        if d.get("subtype") == "preprint":
            rtype = "preprint"
        venue = d.get("container", "")
        if venue and d.get("volume"):
            venue += f" {d['volume']}"
        if venue and d.get("page"):
            venue += f", {d['page']}"
        pre = [arxiv_from(p) for p in d.get("preprints", [])]
        out.append(record("crossref", doi, d["title"], d["authors"], d.get("date", ""), venue, doi, "",
                          d.get("url", ""), rtype,
                          extra={"preprint_arxiv": [p for p in pre if p],
                                 "venue_short": d.get("short_container", "")}))
    return out


def parse_manual(adds) -> list[dict]:
    out = []
    for i, a in enumerate(adds or []):
        date = str(a.get("date") or (f"{a['year']}-01-01" if a.get("year") else ""))
        out.append(record("manual", f"add-{i}", a.get("title", ""), a.get("authors") or [], date,
                          a.get("venue", ""), a.get("doi", ""), str(a.get("arxiv", "") or ""),
                          a.get("url", ""), a.get("type", "other"), a.get("abstract", "")))
    return out


# ───────────────────────────────── merging ─────────────────────────────────────


class DSU:
    def __init__(self, n):
        self.p = list(range(n))
        self.why: dict[tuple[int, int], str] = {}

    def find(self, a):
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a, b, why):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra
            self.why[(a, b)] = why


def matches(rec: dict, m: dict) -> bool:
    if m.get("doi") and norm_doi(m["doi"]) == rec["doi"]:
        return True
    if m.get("arxiv") and str(m["arxiv"]) == rec["arxiv"]:
        return True
    if m.get("title") and norm_title(m["title"]) == norm_title(rec["title"]):
        return True
    return False


def titles_match(a: dict, b: dict) -> bool:
    ta, tb = a["_nt"], b["_nt"]
    if not ta or not tb:
        return False
    if ta != tb:
        if min(len(ta), len(tb)) < 25:
            return False
        if difflib.SequenceMatcher(None, ta, tb).ratio() < 0.92:
            return False
    if a["year"] and b["year"] and abs(a["year"] - b["year"]) > 3:
        return False
    sa = {surname(x) for x in a["authors"]}
    sb = {surname(x) for x in b["authors"]}
    return not sa or not sb or bool(sa & sb)


def cluster(recs: list[dict], merges) -> list[list[int]]:
    for r in recs:
        r["_nt"] = norm_title(r["title"])
    dsu = DSU(len(recs))
    by_key: dict[str, int] = {}
    for i, r in enumerate(recs):
        keys = []
        if r["doi"]:
            keys.append("doi:" + r["doi"])
        if r["arxiv"]:
            keys.append("arxiv:" + r["arxiv"])
        if r.get("journal_doi"):
            keys.append("doi:" + r["journal_doi"])
        for p in r.get("preprint_arxiv") or []:
            keys.append("arxiv:" + p)
        for k in keys:
            if k in by_key:
                dsu.union(by_key[k], i, f"same {k.split(':')[0]} {k.split(':', 1)[1]}")
            else:
                by_key[k] = i
    # Fuzzy titles: compare one representative per (normalized title) bucket
    for i in range(len(recs)):
        for j in range(i + 1, len(recs)):
            if dsu.find(i) != dsu.find(j) and titles_match(recs[i], recs[j]):
                dsu.union(i, j, "matching title")
    for group in merges or []:
        idx = [i for i, r in enumerate(recs) if any(matches(r, m) for m in group)]
        for i in idx[1:]:
            dsu.union(idx[0], i, "overrides.yml merge")
    groups: dict[int, list[int]] = {}
    for i in range(len(recs)):
        groups.setdefault(dsu.find(i), []).append(i)
    return list(groups.values())


def pick(recs: list[dict], field: str, order: list[str]):
    for src in order:
        for r in recs:
            if r["source"] == src and r.get(field):
                return r[field]
    return None


def merge_group(recs: list[dict], cfg: dict) -> dict:
    sources = sorted({r["source"] for r in recs})
    published = [r for r in recs if r["doi"] and r["type"] not in ("preprint",)]
    # DOI of the published version: prefer one Crossref knows as a journal article
    doi = ""
    for pref in ("journal", "conference", "thesis", "other"):
        cands = [r["doi"] for r in published if r["type"] == pref]
        if cands:
            doi = max(set(cands), key=cands.count)
            break
    if not doi and published:
        doi = published[0]["doi"]
    arxiv = next((r["arxiv"] for r in recs if r["arxiv"]), "")
    pub_recs = [r for r in recs if r["doi"] == doi] if doi else []

    order_pub = ["manual", "crossref", "openalex", "orcid", "scholars_duke", "google_scholar", "arxiv"]
    order_pre = ["manual", "arxiv", "orcid", "scholars_duke", "openalex", "google_scholar", "crossref"]
    pool = pub_recs or recs
    title = pick(pool, "title", order_pub if doi else order_pre) or pick(recs, "title", order_pre)

    # Authors: the longest full list from a source that gives full names
    best = []
    for src in ["manual", "crossref", "arxiv", "openalex", "orcid", "scholars_duke", "google_scholar"]:
        for r in recs:
            if r["source"] == src and len(r["authors"]) > len(best):
                best = r["authors"]
        if best and src in ("manual", "crossref", "arxiv"):
            break

    # Type: best (most "published") type seen
    types = [r["type"] for r in recs if r["type"] in TYPE_RANK]
    rtype = min(types, key=TYPE_RANK.get) if types else "other"
    if rtype != "preprint" and not doi and arxiv and not any(r["type"] == rtype and r["venue"] for r in recs):
        rtype = "preprint"

    if doi:
        venue = pick(pub_recs, "venue", ["manual", "crossref", "openalex", "scholars_duke", "orcid", "google_scholar"]) or ""
        date = pick(pub_recs, "date", ["manual", "crossref", "openalex", "scholars_duke", "orcid"]) or ""
    else:
        venue = pick(recs, "venue", ["manual", "openalex", "scholars_duke", "orcid", "google_scholar"]) or ""
        date = ""
    if rtype == "preprint":
        venue = f"arXiv:{arxiv}" if arxiv else (venue or "Preprint")
        date = pick(recs, "date", ["manual", "arxiv", "openalex", "orcid", "scholars_duke"]) or ""
    if not date:
        dated = [r for r in recs if r["date"] and not r.get("date_is_year_only")]
        date = min((r["date"] for r in dated), default="") or next((r["date"] for r in recs if r["date"]), "")
    year = int(date[:4]) if date else None
    if year and venue and str(year) not in venue and rtype in ("journal", "conference"):
        venue += f" ({year})"

    venue_short = pick(pub_recs, "venue_short", ["crossref"]) if doi else ""
    abstract = pick(recs, "abstract", ["manual", "arxiv", "scholars_duke", "openalex", "orcid"]) or ""
    url = f"https://doi.org/{doi}" if doi else (f"https://arxiv.org/abs/{arxiv}" if arxiv else
                                                 pick(recs, "url", ["manual", "orcid", "scholars_duke", "google_scholar", "openalex"]) or "")
    return {
        "title": title, "authors": best, "date": date, "year": year, "venue": venue,
        "venue_short": venue_short or "", "type": rtype, "doi": doi, "arxiv": arxiv, "url": url,
        "pdf": f"https://arxiv.org/pdf/{arxiv}" if arxiv else "", "abstract": abstract,
        "sources": sources, "_recs": recs,
    }


# ───────────────────────── lab members, topics, display ────────────────────────


def load_people() -> list[dict]:
    """Front matter of every _people/*.md file, plus its slug."""
    out = []
    for f in sorted((ROOT / "_people").glob("*.md")):
        text = f.read_text(encoding="utf-8")
        m = re.match(r"---\s*\n(.*?)\n---", text, re.S)
        if m:
            fm = yaml.safe_load(m.group(1)) or {}
            fm["slug"] = f.stem
            out.append(fm)
    return out


def lab_matchers(people: list[dict]):
    keys: dict[tuple[str, str], str] = {}
    for p in people or []:
        names = [p.get("name", "")] + list(p.get("pub_names") or [])
        for n in names:
            n = re.sub(r"\(.*?\)", "", n)
            f = format_name(n)
            if not f:
                continue
            keys.setdefault((surname(f), strip_accents(f)[0].lower()), p["slug"])
    return keys


def lab_slug(name: str, keys) -> str:
    return keys.get((surname(name), strip_accents(name)[0].lower()), "") if name else ""


def is_lab(name: str, keys) -> bool:
    return bool(lab_slug(name, keys))


def short_authors(authors, keys, max_n):
    full = [{"name": a, "lab": is_lab(a, keys)} for a in authors]
    if not max_n or max_n <= 0 or len(full) <= max_n + 1:
        return full, False
    shown = full[:max_n]
    later_lab = [a for a in full[max_n:] if a["lab"]]
    if later_lab:
        shown.append({"gap": True})
        shown.extend(later_lab)
    return shown, True


def keyword_re(k: str):
    """Whole-word, case-insensitive match that also accepts a plural ending."""
    return re.compile(r"(?<![a-z0-9])" + re.escape(k.lower()) + r"(?:s|es)?(?![a-z0-9])")


def topics_for(item, areas) -> list[str]:
    text = (item["title"] + " " + item["abstract"]).lower()
    return [a["id"] for a in areas or []
            if any(keyword_re(k).search(text) for k in a.get("keywords") or [])]


def safe_url(u) -> str:
    """Links from outside databases end up in href attributes: keep only http(s)."""
    u = (u or "").strip()
    return u if re.match(r"https?://", u, re.I) else ""


def slug_of(item) -> str:
    base = item["doi"] or (f"arxiv-{item['arxiv']}" if item["arxiv"] else norm_title(item["title"])[:60])
    return re.sub(r"[^a-z0-9]+", "-", base.lower()).strip("-")


# ───────────────────────── personal (non-lab) papers ───────────────────────────


def personal_publications(people, keys, max_n, offline) -> dict:
    """Papers listed under `other_publications:` in a person's _people/ file.

    Each entry gives an arXiv id and/or DOI (metadata is looked up) and may override
    title, authors, venue, date, type or note. They appear only on that person's page.
    """
    wants = {p["slug"]: [e for e in (p.get("other_publications") or []) if isinstance(e, dict)] for p in people}
    ids = sorted({str(e["arxiv"]).strip() for v in wants.values() for e in v if e.get("arxiv")})
    dois = sorted({norm_doi(e["doi"]) for v in wants.values() for e in v if e.get("doi")})
    arx, cr = load_cache("arxiv", {}), load_cache("crossref", {})
    if not offline:
        try:
            arx = fetch_arxiv(ids, arx)
            save_cache("arxiv", arx)
        except Exception as e:  # noqa: BLE001
            log(f"!! arXiv lookup for personal papers failed: {e}")
        try:
            cr = fetch_crossref(dois, cr)
            save_cache("crossref", cr)
        except Exception as e:  # noqa: BLE001
            log(f"!! Crossref lookup for personal papers failed: {e}")
    out = {}
    for slug, entries in wants.items():
        items = []
        for i, e in enumerate(entries):
            a, d = str(e.get("arxiv") or "").strip(), norm_doi(e.get("doi"))
            recs = []
            if a and a in arx:
                recs += parse_arxiv({a: arx[a]})
            if d and d in cr:
                recs += parse_crossref({d: cr[d]})
            if e.get("title"):
                date = str(e.get("date") or (f"{e['year']}-01-01" if e.get("year") else ""))
                recs.append(record("manual", f"{slug}-{i}", e["title"], e.get("authors") or [], date,
                                   e.get("venue", ""), d, a, e.get("url", ""),
                                   e.get("type") or ("journal" if d else "preprint" if a else "other"),
                                   e.get("abstract", "")))
            if not recs:
                log(f"!! {slug}: couldn't look up {e}; add a title: to the entry")
                continue
            it = merge_group(recs, {})
            it.pop("_recs", None)
            for k in ("venue", "note", "type", "url"):
                if e.get(k):
                    it[k] = e[k]
            it["url"], it["pdf"] = safe_url(it.get("url")), safe_url(it.get("pdf"))
            it["authors_shown"], it["authors_truncated"] = short_authors(it["authors"], keys, max_n)
            it["n_authors"] = len(it["authors"])
            it["id"] = slug + "-" + slug_of(it)
            it["topics"] = []
            items.append(it)
        if items:
            out[slug] = sorted(items, key=lambda x: x["date"] or "", reverse=True)
    return out


# ─────────────────────────────────── main ──────────────────────────────────────


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--offline", action="store_true", help="use cached responses only")
    args = ap.parse_args()

    cfg = yaml.safe_load((PUB_DIR / "sources.yml").read_text()) or {}
    ov = yaml.safe_load((PUB_DIR / "overrides.yml").read_text()) or {}
    people = load_people()
    areas = yaml.safe_load((ROOT / "_data" / "research.yml").read_text()) or []
    listed, helpers = cfg.get("listed") or {}, cfg.get("helpers") or {}
    filters = cfg.get("filters") or {}
    status: dict[str, str] = {}
    recs: list[dict] = []

    if listed.get("orcid"):
        recs += parse_orcid(with_cache("orcid", lambda: fetch_orcid(listed["orcid"]), args.offline, status))
    if listed.get("scholars_duke"):
        recs += parse_scholars_duke(with_cache("scholars_duke", lambda: fetch_scholars_duke(listed["scholars_duke"]), args.offline, status))
    gs = listed.get("google_scholar") or {}
    key = os.environ.get("SERPAPI_KEY")
    if gs.get("user_id") and key:
        recs += parse_google_scholar_serpapi(with_cache("google_scholar", lambda: fetch_google_scholar_serpapi(gs["user_id"], key), args.offline, status))
    elif gs.get("user_id") and load_cache("google_scholar") is not None:
        recs += parse_google_scholar_serpapi(load_cache("google_scholar"))
        status["google_scholar"] = "cached (no SERPAPI_KEY set)"
    else:
        status["google_scholar"] = "skipped (set user_id in sources.yml and a SERPAPI_KEY secret)"
    bib = ROOT / (gs.get("bibtex_file") or "publications/google-scholar.bib")
    if bib.exists():
        recs += parse_bibtex(bib.read_text(encoding="utf-8", errors="replace"))
        status["google_scholar_bibtex"] = f"ok ({bib.relative_to(ROOT)})"
    recs += parse_manual(ov.get("add"))

    if helpers.get("openalex"):
        recs += parse_openalex(with_cache("openalex", lambda: fetch_openalex(helpers["openalex"]), args.offline, status))

    if helpers.get("arxiv"):
        ids = sorted({r["arxiv"] for r in recs if r["arxiv"]})
        cached = load_cache("arxiv", {})
        data = cached if args.offline else with_cache("arxiv", lambda: fetch_arxiv(ids, cached), False, status)
        status.setdefault("arxiv", "cached (offline run)")
        recs += parse_arxiv({k: v for k, v in (data or {}).items() if k in ids})
    if helpers.get("crossref"):
        dois = sorted({r["doi"] for r in recs if r["doi"]} | {r.get("journal_doi") for r in recs if r.get("journal_doi")})
        cached = load_cache("crossref", {})
        data = cached if args.offline else with_cache("crossref", lambda: fetch_crossref(dois, cached), False, status)
        status.setdefault("crossref", "cached (offline run)")
        recs += parse_crossref({k: v for k, v in (data or {}).items() if k in dois})

    # Drop junk before clustering so it can't glue real papers together
    pats = [re.compile(p, re.I) for p in filters.get("exclude_title_patterns") or []]
    excluded_types = set(filters.get("exclude_types") or [])
    dropped = []
    kept = []
    for r in recs:
        if not r["title"]:
            continue
        why = ("type " + r["type"]) if r["type"] in excluded_types else \
              ("title pattern" if any(p.search(r["title"]) for p in pats) else "")
        if not why and filters.get("min_year") and r["year"] and r["year"] < filters["min_year"]:
            why = f"before {filters['min_year']}"
        (dropped if why else kept).append((r, why))
    recs = [r for r, _ in kept]

    groups = cluster(recs, ov.get("merge"))
    items, candidates, hidden = [], [], []
    for g in groups:
        grs = [recs[i] for i in g]
        item = merge_group(grs, cfg)
        if any(matches(r, h) for r in grs for h in ov.get("hide") or []):
            hidden.append(item)
            continue
        listed_by = {r["source"] for r in grs} & LISTED
        promoted = any(matches(r, inc) for r in grs for inc in ov.get("include") or [])
        if not listed_by and not promoted:
            if any(r["source"] == "openalex" for r in grs):
                candidates.append(item)
            continue
        for e in ov.get("edit") or []:
            if any(matches(r, e.get("match") or {}) for r in grs):
                for k, v in e.items():
                    if k != "match":
                        item[k] = v
                if "date" in e and "year" not in e:
                    item["year"] = int(str(e["date"])[:4])
        items.append(item)

    keys = lab_matchers(people)
    max_n = (cfg.get("display") or {}).get("max_authors", 8)
    out_items = []
    for it in items:
        recs_ = it.pop("_recs")
        it.setdefault("topics", None)
        if not it.get("topics"):
            it["topics"] = topics_for(it, areas)
        shown, truncated = short_authors(it["authors"], keys, max_n)
        it["authors_shown"] = shown
        it["authors_truncated"] = truncated
        it["url"], it["pdf"] = safe_url(it.get("url")), safe_url(it.get("pdf"))
        it["n_authors"] = len(it["authors"])
        it["people"] = sorted({lab_slug(a, keys) for a in it["authors"]} - {""})
        it["id"] = slug_of(it)
        it["merged_from"] = len(recs_)
        it["source_labels"] = [SOURCE_LABELS.get(s, s) for s in it["sources"] if s in LISTED]
        out_items.append(it)
    out_items.sort(key=lambda x: (x["date"] or "0000", x["title"]), reverse=True)

    personal = personal_publications(people, keys, max_n, args.offline)
    for slug_, items_ in list(personal.items()):
        mine = {(x["doi"], x["arxiv"]) for x in out_items if slug_ in x["people"]}
        ids_ = {i for pair in mine for i in pair if i}
        personal[slug_] = [x for x in items_ if not ({x["doi"], x["arxiv"]} & ids_)]
        if not personal[slug_]:
            del personal[slug_]
    old_personal = json.loads(PERSONAL_JSON.read_text()) if PERSONAL_JSON.exists() else None
    if personal != old_personal:
        PERSONAL_JSON.write_text(json.dumps(personal, indent=1, ensure_ascii=False) + "\n")

    n_listed_recs = sum(1 for r in recs if r["source"] in LISTED)
    payload = {
        "updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "count": len(out_items),
        "sources": [SOURCE_LABELS.get(k, k) for k in ("orcid", "scholars_duke", "google_scholar")
                    if status.get(k, "").startswith(("ok", "cached"))],
        "items": out_items,
    }
    # Only touch the files when the list itself changed, so the weekly run doesn't make
    # a commit just to bump a timestamp. "updated" therefore means "last changed".
    previous = json.loads(OUT_JSON.read_text()) if OUT_JSON.exists() else {}
    changed = {k: v for k, v in previous.items() if k != "updated"} != {k: v for k, v in payload.items() if k != "updated"}
    if changed:
        OUT_JSON.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n")
    else:
        payload["updated"] = previous.get("updated", payload["updated"])

    # ── report ──
    lines = [
        "# Publication update report", "",
        f"List last changed: {payload['updated']}. This file is rewritten by `scripts/update_publications.py`; "
        "fix problems in `publications/overrides.yml`, not here.", "",
        "## Sources", "", "| Source | Status | Records |", "|---|---|---|",
    ]
    counts: dict[str, int] = {}
    for r, _ in kept + dropped:
        counts[r["source"]] = counts.get(r["source"], 0) + 1
    for k, v in status.items():
        src = "google_scholar" if k == "google_scholar_bibtex" else k
        lines.append(f"| {SOURCE_LABELS.get(k, k)}{' (BibTeX)' if k.endswith('bibtex') else ''} | {v} | {counts.get(src, 0)} |")
    lines += ["", f"**{len(out_items)} papers listed** from {n_listed_recs} records in the listed sources "
              f"(plus helper records).", ""]
    merged = [it for it in out_items if it["merged_from"] > 1]
    lines += ["## Listed papers and what was merged into each", "",
              "Each line is one entry on the site; the indented lines are the records merged into it.", ""]
    for it in out_items:
        lines.append(f"- **{it['title']}** — {it['venue'] or it['type']} ({it['year']})")
        grp = next(g for g in groups if any(
            (recs[i]["doi"] and recs[i]["doi"] == it["doi"]) or (recs[i]["arxiv"] and recs[i]["arxiv"] == it["arxiv"])
            or recs[i]["_nt"] == norm_title(it["title"]) for i in g))
        for i in grp:
            r = recs[i]
            ident = r["doi"] or (f"arXiv:{r['arxiv']}" if r["arxiv"] else "")
            lines.append(f"  - {SOURCE_LABELS.get(r['source'], r['source'])}: “{r['title'][:90]}” {ident} [{r['type']}]")
    lines += ["", "## Candidates (found only by OpenAlex, not listed)", "",
              "Add one with an `include:` entry in overrides.yml if it belongs on the site.", ""]
    lines += [f"- “{c['title']}” — {c['venue'] or c['type']} ({c['year']}) {c['doi'] or c['arxiv']}"
              for c in sorted(candidates, key=lambda c: c['date'] or '', reverse=True)] or ["- none"]
    lines += ["", "## Hidden by overrides.yml", ""] + ([f"- “{h['title']}”" for h in hidden] or ["- none"])
    drop_listed = [(r, w) for r, w in dropped if r["source"] in LISTED]
    lines += ["", "## Records skipped by the filters in sources.yml", ""]
    lines += [f"- {SOURCE_LABELS.get(r['source'])}: “{r['title'][:90]}” ({w})" for r, w in drop_listed] or ["- none"]
    if log_lines:
        lines += ["", "## Warnings", ""] + [f"- {l}" for l in log_lines]
    REPORT.write_text("\n".join(lines) + "\n")

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as fh:
            fh.write("\n".join(lines[:lines.index("## Listed papers and what was merged into each")]) + "\n")
            fh.write(f"\n{len(merged)} entries were merged from several records; "
                     f"{len(candidates)} candidates. Full details: publications/report.md\n")
    print(f"{len(out_items)} papers ({len(merged)} merged from duplicates), {len(candidates)} candidates, "
          f"{len(hidden)} hidden. " + (f"Updated {OUT_JSON.relative_to(ROOT)}." if changed else "No changes to the list."))
    for k, v in status.items():
        print(f"  {SOURCE_LABELS.get(k, k):<22} {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
