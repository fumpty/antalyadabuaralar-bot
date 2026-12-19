"""Etkinlik toplayıcı: sources.txt'deki sayfalardan Antalya etkinliklerini çekip events.csv'ye ekler.

Sayfaların içine gömülü schema.org "Event" verisini (JSON-LD) okur. Çoğu bilet ve konser
sitesi bu veriyi arama motorları için zaten koyuyor. robots.txt'nin izin vermediği sayfalara girmez.

  python collect.py          # topla ve events.csv'ye ekle
  python collect.py --dry    # sadece bulduklarını yazdır, dosyaya dokunma
"""
import csv, html, json, re, sys, time, datetime as dt, urllib.request, urllib.parse, urllib.robotparser
from pathlib import Path

ROOT = Path(__file__).parent
EVENTS, SOURCES = ROOT / "events.csv", ROOT / "sources.txt"
UA = "antalyadabuaralar-bot/1.0 (+https://instagram.com/antalyadabuaralar)"
FIELDS = ["date", "time", "title", "venue", "region", "category", "note", "source_url", "posted"]
DAYS_MAX = 90            # en fazla kaç gün sonrasına kadar etkinlik alınsın
MAX_NEW = 40             # tek çalışmada en fazla kaç yeni etkinlik eklensin
FOLLOW_LINKS = 25        # liste sayfasında JSON-LD yoksa en fazla kaç etkinlik linki açılsın
ANTALYA = ["antalya", "muratpaşa", "muratpasa", "konyaaltı", "konyaalti", "kepez", "lara", "aksu",
           "döşemealtı", "alanya", "manavgat", "side", "serik", "belek", "kemer", "kaş", "kas", "kalkan",
           "demre", "finike", "kumluca", "gazipaşa", "aspendos"]
TYPES = {"MusicEvent": "Konser", "TheaterEvent": "Tiyatro", "ComedyEvent": "Stand-up",
         "Festival": "Festival", "ExhibitionEvent": "Sergi", "DanceEvent": "Dans",
         "ChildrensEvent": "Çocuk", "SportsEvent": "Spor", "BusinessEvent": "Fuar"}
WORDS = [("stand", "Stand-up"), ("komedi", "Stand-up"), ("tiyatro", "Tiyatro"), ("oyun", "Tiyatro"),
         ("festival", "Festival"), ("fuar", "Fuar"), ("sergi", "Sergi"), ("bale", "Dans"),
         ("opera", "Konser"), ("konser", "Konser"), ("dj", "Konser")]

_robots = {}


def allowed(url):
    p = urllib.parse.urlparse(url)
    base = f"{p.scheme}://{p.netloc}"
    if base not in _robots:
        rp = urllib.robotparser.RobotFileParser(base + "/robots.txt")
        try:
            rp.read()
        except Exception:
            rp = None
        _robots[base] = rp
    rp = _robots[base]
    return True if rp is None else rp.can_fetch(UA, url)


def get(url):
    if not allowed(url):
        print("  robots.txt izin vermiyor, atlandı:", url)
        return ""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "tr,en;q=0.8"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read().decode("utf-8", "replace")
    except Exception as e:
        print("  açılamadı:", url, "-", e)
        return ""
    finally:
        time.sleep(1.5)  # siteleri yormamak için


def jsonld(page):
    out = []
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page, re.S | re.I):
        try:
            data = json.loads(html.unescape(block.strip()))
        except Exception:
            continue
        stack = [data]
        while stack:
            x = stack.pop()
            if isinstance(x, list):
                stack.extend(x)
            elif isinstance(x, dict):
                t = x.get("@type")
                t = t if isinstance(t, list) else [t]
                if any(isinstance(i, str) and i.endswith("Event") or i == "Festival" for i in t):
                    out.append(x)
                for k in ("@graph", "itemListElement", "item", "subEvent", "event", "events"):
                    if k in x:
                        stack.append(x[k])
    return out


def text(v):
    if isinstance(v, list):
        v = v[0] if v else ""
    if isinstance(v, dict):
        v = v.get("name", "")
    return html.unescape(str(v or "")).strip()


def to_row(e, source):
    start = text(e.get("startDate"))
    m = re.match(r"(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2}))?", start)
    if not m:
        return None
    loc = e.get("location") or {}
    loc = loc[0] if isinstance(loc, list) and loc else loc
    loc = loc if isinstance(loc, dict) else {"name": str(loc)}
    addr = loc.get("address") or {}
    if isinstance(addr, str):
        addr = {"streetAddress": addr}
    place = " ".join(text(addr.get(k)) for k in ("streetAddress", "addressLocality", "addressRegion")) + " " + text(loc.get("name"))
    if not any(re.search(r"\b" + w + r"\b", place.lower()) for w in ANTALYA):
        return None
    t = e.get("@type")
    t = t if isinstance(t, list) else [t]
    cat = next((TYPES[i] for i in t if i in TYPES), "")
    title = clean(text(e.get("name")))
    if not cat:
        low = (title + " " + text(e.get("description"))[:200]).lower()
        cat = next((c for w, c in WORDS if w in low), "Etkinlik")
    region = text(addr.get("addressLocality")) or "Antalya"
    return {"date": m.group(1), "time": m.group(2) or "", "title": title[:80],
            "venue": text(loc.get("name"))[:60] or region, "region": region[:30], "category": cat,
            "note": "", "source_url": text(e.get("url")) or source, "posted": ""}


def links(page, base):
    host = urllib.parse.urlparse(base).netloc
    seen, out = set(), []
    for h in re.findall(r'href="([^"#]+)"', page):
        u = urllib.parse.urljoin(base, html.unescape(h))
        if urllib.parse.urlparse(u).netloc == host and re.search(r"/(etkinlik|event|concert|e-)", u) and u not in seen:
            seen.add(u)
            out.append(u)
    return out[:FOLLOW_LINKS]


def clean(t):
    return re.sub(r"\s+@\s+.*$", "", t).strip()


def key(r):
    return r["date"] + "|" + re.sub(r"[^a-z0-9çğıöşü]", "", clean(r["title"]).lower())


def main(dry):
    with open(EVENTS, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    fixed = 0
    for r in rows:  # eski "Sanatçı @ Mekân" başlıklarını düzelt
        if not r.get("posted") and clean(r["title"]) != r["title"]:
            r["title"] = clean(r["title"])
            fixed += 1
    known = {key(r) for r in rows}
    today = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=3)).date()
    new = []
    for src in [l.strip() for l in SOURCES.read_text(encoding="utf-8").splitlines()]:
        if not src or src.startswith("#"):
            continue
        print("Kaynak:", src)
        page = get(src)
        events = jsonld(page)
        if not events and page:
            for u in links(page, src):
                events += [dict(e, url=e.get("url") or u) for e in jsonld(get(u))]
        found = 0
        for e in events:
            r = to_row(e, src)
            if not r or not r["title"]:
                continue
            d = dt.date.fromisoformat(r["date"])
            if not today <= d <= today + dt.timedelta(days=DAYS_MAX) or key(r) in known:
                continue
            known.add(key(r))
            new.append(r)
            found += 1
        print(f"  {len(events)} etkinlik verisi, {found} yeni Antalya etkinliği")
    new = sorted(new, key=lambda r: r["date"])[:MAX_NEW]
    for r in new:
        print("  +", r["date"], r["time"], r["title"], "-", r["venue"], f"({r['category']})")
    if dry or not (new or fixed):
        print("Eklenecek yeni etkinlik yok." if not new else "(--dry: dosyaya yazılmadı)")
        return
    with open(EVENTS, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows([{k: r.get(k, "") for k in FIELDS} for r in rows + new])
    print(len(new), "etkinlik events.csv'ye eklendi,", fixed, "başlık düzeltildi.")


if __name__ == "__main__":
    main("--dry" in sys.argv)
