"""@antalyadabuaralar otomatik paylaşım botu.

Kullanım:
  python bot.py render    # sıradaki etkinlikler için görsel üretir, pending.json yazar
  python bot.py publish   # pending.json'daki postları Instagram'a atar, events.csv'yi işaretler
  python bot.py preview   # sadece görsel üretir, hiçbir şey paylaşmaz (deneme için)

Ortam değişkenleri (GitHub Secrets):
  IG_USER_ID       Instagram işletme hesabının ID'si
  IG_ACCESS_TOKEN  Uzun ömürlü erişim token'ı
  IMAGE_BASE_URL   Görsellerin herkese açık adresi, ör.
                   https://raw.githubusercontent.com/<kullanici>/<repo>/main/posts
İsteğe bağlı:
  GRAPH_BASE       varsayılan https://graph.facebook.com/v21.0
  DAYS_AHEAD       kaç gün sonrasına kadar etkinlikler paylaşılsın (varsayılan 14)
  MAX_PER_RUN      tek çalışmada en fazla kaç post (varsayılan 3)
"""
import csv, json, os, re, sys, time, datetime as dt, urllib.request, urllib.parse
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).parent
EVENTS = ROOT / "events.csv"
POSTS = ROOT / "posts"
PENDING = ROOT / "pending.json"
HANDLE = "@antalyadabuaralar"

ORANGE, TEAL, SAND, WHITE = "#FF6A13", "#06363A", "#F3E9DC", "#FFFFFF"
AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz",
         "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
TAGS = {"Yılbaşı": "#yılbaşı #yılbaşı2027 #antalyayılbaşı",
        "Konser": "#antalyakonser #konser", "Tiyatro": "#antalyatiyatro #tiyatro",
        "Festival": "#antalyafestival #festival", "Fuar": "#antalyafuar #anfaş",
        "Stand-up": "#antalyastandup #standup", "Çocuk": "#antalyaçocuketkinlikleri #çocuktiyatrosu"}


def font(name, size, bold=False):
    f = ImageFont.truetype(str(ROOT / "fonts" / name), size)
    if bold:
        try:
            f.set_variation_by_name("Bold")
        except Exception:
            pass
    return f


def today():
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=3)).date()  # İstanbul saati


def load():
    with open(EVENTS, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def save(rows):
    with open(EVENTS, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def due(rows):
    t, ahead = today(), int(os.getenv("DAYS_AHEAD", "14"))
    out = []
    for i, r in enumerate(rows):
        d = dt.date.fromisoformat(r["date"])
        if not r.get("posted") and t <= d <= t + dt.timedelta(days=ahead):
            out.append((d, i))
    out.sort()
    return [i for _, i in out[: int(os.getenv("MAX_PER_RUN", "3"))]]


def wrap(draw, text, f, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        test = (cur + " " + w).strip()
        if draw.textlength(test, font=f) <= width or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = w
    return lines + ([cur] if cur else [])


def clean(t):
    return re.sub(r"\s+@\s+.*$", "", t).strip()


def fit(d, t, f, w):
    if d.textlength(t, font=f) <= w:
        return t
    while t and d.textlength(t + "…", font=f) > w:
        t = t[:-1]
    return t.rstrip(" ,-") + "…"


def render(r, path):
    W, H, P = 1080, 1350, 80
    im = Image.new("RGB", (W, H), TEAL)
    d = ImageDraw.Draw(im)
    d.ellipse((W - 380, -260, W + 260, 380), fill=ORANGE)
    date = dt.date.fromisoformat(r["date"])
    # tarih rozeti
    d.rounded_rectangle((P, P, P + 230, P + 230), 36, fill=WHITE)
    big = font("ArchivoBlack-Regular.ttf", 110)
    num = str(date.day)
    d.text((P + 115, P + 92), num, font=big, fill=TEAL, anchor="mm")
    d.text((P + 115, P + 182), AYLAR[date.month - 1].upper(), font=font("Inter.ttf", 34, True), fill=ORANGE, anchor="mm")
    # kategori
    d.text((P, P + 300), r["category"].upper(), font=font("Inter.ttf", 40, True), fill="#FFB48A")
    # başlık
    size, y = 120, P + 370
    while size > 60:
        tf = font("ArchivoBlack-Regular.ttf", size)
        lines = wrap(d, clean(r["title"]).replace(" · ", " & "), tf, W - 2 * P)
        if len(lines) <= 3:
            break
        size -= 8
    for ln in lines:
        d.text((P, y), ln, font=tf, fill=WHITE)
        y += int(size * 1.05)
    # mekan kartı
    y = min(max(y + 50, 900), H - P - 230 - 70)
    d.rounded_rectangle((P, y, W - P, y + 230), 32, fill=WHITE)
    sub = font("Inter.ttf", 40, True)
    small = font("Inter.ttf", 32)
    when = GUNLER[date.weekday()] + (" · " + r["time"] if r.get("time") else "")
    cw = W - 2 * P - 80
    d.text((P + 40, y + 40), fit(d, r["venue"], sub, cw), font=sub, fill=TEAL)
    d.text((P + 40, y + 100), fit(d, r["region"] + " · " + when, small, cw), font=small, fill="#4A5E60")
    if r.get("note"):
        d.text((P + 40, y + 155), fit(d, r["note"], small, cw), font=small, fill=ORANGE)
    d.text((W - P, H - P), HANDLE, font=font("Inter.ttf", 34, True), fill=WHITE, anchor="rs")
    im.save(path, "JPEG", quality=92)


def caption(r):
    date = dt.date.fromisoformat(r["date"])
    tarih = f"{date.day} {AYLAR[date.month - 1]} {GUNLER[date.weekday()]}"
    lines = [clean(r["title"]), f"📍 {r['venue']}, {r['region']}", f"🗓 {tarih}" + (f" · {r['time']}" if r.get("time") else "")]
    if r.get("note"):
        lines.append(r["note"])
    lines += ["", "Antalya'da bu aralar ne var? Takipte kal 👉 " + HANDLE, "",
              "#antalya #antalyaetkinlik #antalyadabuaralar " + TAGS.get(r["category"], "")]
    return "\n".join(lines)


def api(path, params):
    base = os.getenv("GRAPH_BASE", "https://graph.facebook.com/v21.0")
    params["access_token"] = os.environ["IG_ACCESS_TOKEN"]
    req = urllib.request.Request(f"{base}/{path}", data=urllib.parse.urlencode(params).encode(), method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Instagram API hatası {e.code}: {e.read().decode()}")


def cmd_render(preview=False):
    rows = load()
    POSTS.mkdir(exist_ok=True)
    pending = []
    for i in due(rows):
        r = rows[i]
        name = f"{r['date']}-{i}.jpg"
        render(r, POSTS / name)
        pending.append({"row": i, "image": name, "caption": caption(r)})
        print("Hazır:", name, "-", r["title"])
    if not preview:
        PENDING.write_text(json.dumps(pending, ensure_ascii=False, indent=2), encoding="utf-8")
    if not pending:
        print("Paylaşılacak etkinlik yok.")


def cmd_publish():
    if not PENDING.exists():
        return print("pending.json yok.")
    pending, rows = json.loads(PENDING.read_text(encoding="utf-8")), load()
    uid, base_url = os.environ["IG_USER_ID"], os.environ["IMAGE_BASE_URL"].rstrip("/")
    for p in pending:
        c = api(f"{uid}/media", {"image_url": f"{base_url}/{p['image']}", "caption": p["caption"]})
        for _ in range(10):  # medya hazır olana kadar kısa bekleme
            time.sleep(5)
            try:
                api(f"{uid}/media_publish", {"creation_id": c["id"]})
                break
            except SystemExit as e:
                last = e
        else:
            raise last
        rows[p["row"]]["posted"] = today().isoformat()
        save(rows)
        print("Paylaşıldı:", rows[p["row"]]["title"])
        time.sleep(30)
    PENDING.unlink()


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "preview"
    {"render": cmd_render, "preview": lambda: cmd_render(True), "publish": cmd_publish}[cmd]()
