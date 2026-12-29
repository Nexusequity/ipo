"""IPO Tracker dashboard updater.

    python update.py prices      # 10:30 and 15:00 runs: CMP / Change % of every listed row (TradingView via tvdatafeed)
    python update.py ipos        # 16:00 run: new/upcoming IPOs from Chittorgarh; rows that listed switch to Listed
    add --dry-run to print what would change without writing the HTML.

The data stays inside "IPO Tracker.html" (const DATA = [...]) so the page still opens by double-click.
Every write keeps a copy of the previous file in backups/.
"""
import json
import logging
import re
import shutil
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import requests
from tvDatafeed import TvDatafeed, Interval

ROOT = Path(__file__).resolve().parent
HTML = ROOT / "IPO Tracker.html"
BSE_MAP = ROOT / "tv_bse_map.json"          # BSE scrip code -> TradingView BSE ticker
LOG = ROOT / "logs" / "update.log"
BACKUPS = ROOT / "backups"
KEEP_BACKUPS = 30

DATA_RE = re.compile(r"(const DATA = )(\[.*?\])(;\n)", re.S)
LAST_RE = {"prices": re.compile(r'(const LAST_UPDATE = ")(.*?)(")'),       # top-right "Updated ..." button
           "ipos": re.compile(r'(const LAST_IPO_CHECK = ")(.*?)(")')}     # its popup: last Chittorgarh check
FOOTER_RE = re.compile(r"(getElementById\('lastUpdated'\)\.textContent = ')(.*?)(';)")
CHITTOR_API = "https://webnodejs.chittorgarh.com/cloud/report/data-read/82/1/{m}/{y}/{fy}/0/{kind}/0?search="
CHITTOR_HEAD = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.chittorgarh.com/ipo/ipo_dashboard.asp"}
TV_SEARCH = "https://symbol-search.tradingview.com/symbol_search/v3/"
TV_HEAD = {"Origin": "https://www.tradingview.com", "Referer": "https://www.tradingview.com/", "User-Agent": "Mozilla/5.0"}
EXCLUDE = re.compile(r"\b(REIT|InvIT|Trust)\b", re.I)

log = logging.getLogger("ipodash")


# ---------- file helpers ----------
def load():
    text = HTML.read_text(encoding="utf-8")
    return text, json.loads(DATA_RE.search(text).group(2))


def save(text, data, mode, footer=None, dry=False):
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    new = DATA_RE.sub(lambda m: m.group(1) + body + m.group(3), text, count=1)
    if footer:
        new = FOOTER_RE.sub(lambda m: m.group(1) + footer.replace("'", "\\'") + m.group(3), new, count=1)
    new = LAST_RE[mode].sub(lambda m: m.group(1) + f"{datetime.now():%Y-%m-%dT%H:%M}" + m.group(3), new, count=1)
    if dry:
        log.info("dry run: HTML not written")
        return
    BACKUPS.mkdir(exist_ok=True)
    shutil.copy2(HTML, BACKUPS / f"IPO Tracker_{datetime.now():%Y%m%d_%H%M%S}.html")
    for old in sorted(BACKUPS.glob("IPO Tracker_*.html"))[:-KEEP_BACKUPS]:
        old.unlink()
    tmp = HTML.with_suffix(".tmp")
    tmp.write_text(new, encoding="utf-8")
    tmp.replace(HTML)


def norm_tokens(name):
    s = re.sub(r"<.*?>", "", name).lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return [w.rstrip("s") for w in s.split() if w not in ("ltd", "limited", "the", "india", "pvt", "private", "ipo")]


def fmt(d):
    return d.strftime("%d-%b-%Y")


def pdate(s):
    try:
        return datetime.strptime(s, "%d-%b-%Y").date()
    except (TypeError, ValueError):
        return None


# ---------- TradingView ----------
class TV:
    def __init__(self):
        logging.getLogger("tvDatafeed").setLevel(logging.CRITICAL)
        self.tv = TvDatafeed()
        self.bse = json.loads(BSE_MAP.read_text()) if BSE_MAP.exists() else {}
        self.map_changed = False

    def bars(self, sym, ex, n=1):
        for attempt in range(3):
            try:
                df = self.tv.get_hist(sym, ex, Interval.in_daily, n_bars=n)
                if df is not None and len(df):
                    return df
            except Exception as e:  # websocket hiccups
                log.debug("tv %s:%s attempt %d: %s", ex, sym, attempt + 1, e)
            time.sleep(1 + attempt)
            if attempt == 1:
                self.tv = TvDatafeed()
        return None

    def bse_ticker(self, row):
        code = row.get("bseCode") or ""
        if code in self.bse:
            return self.bse[code]
        name = re.sub(r"\b(Ltd|Limited)\.?$", "", row["company"]).strip()
        want = norm_tokens(row["company"])[:2]
        for q in (name, " ".join(name.split()[:2])):
            try:
                hits = requests.get(TV_SEARCH, params={"text": q, "exchange": "BSE", "lang": "en", "search_type": "",
                                                       "domain": "production"}, headers=TV_HEAD, timeout=15).json().get("symbols", [])
            except Exception as e:
                log.warning("TV symbol search failed for %s: %s", row["company"], e)
                return None
            hits = [h for h in hits if h.get("exchange") == "BSE" and norm_tokens(h.get("description", ""))[:2] == want]
            if hits:
                sym = re.sub(r"<.*?>", "", hits[0]["symbol"])
                if code:
                    self.bse[code] = sym
                    self.map_changed = True
                log.info("mapped BSE %s %s -> %s", code, row["company"], sym)
                return sym
        return None

    def where(self, row):
        """(ticker, exchange) to price this row on TradingView."""
        bse_only = row.get("listingAt") in ("BSE SME", "BSE")
        if row.get("symbol") and not bse_only:
            return row["symbol"], "NSE"
        sym = self.bse_ticker(row)
        if not sym and row.get("symbol"):          # BSE-only stock that already carries its ticker
            sym = row["symbol"]
        return (sym, "BSE") if sym else (None, None)

    def save_map(self, dry):
        if self.map_changed and not dry:
            BSE_MAP.write_text(json.dumps(self.bse, indent=1))


# ---------- jobs ----------
def refresh_prices(data, tv, label):
    listed = [d for d in data if d.get("status") == "Listed"]
    ok, failed, bar_dates = 0, [], []
    for d in listed:
        sym, ex = tv.where(d)
        df = tv.bars(sym, ex) if sym else None
        if df is None:
            failed.append(f"{d['company']} ({ex}:{sym})")
            continue
        cmp = round(float(df.close.iloc[-1]), 2)
        bar_dates.append(df.index[-1].date())
        d["cmp"] = cmp
        if d.get("listOpenPrice"):
            d["pctChange"] = round((cmp / d["listOpenPrice"] - 1) * 100, 2)
        ok += 1
    log.info("prices: %d of %d updated", ok, len(listed))
    if failed:
        log.warning("NEEDS OWNER - no TradingView price (kept old CMP) for %d: %s", len(failed), "; ".join(failed))
    as_of = max(bar_dates) if bar_dates else date.today()
    now = datetime.now()
    after_close = (now.hour, now.minute) >= (15, 30)
    when = "closing" if as_of < now.date() or after_close else f"{now:%H:%M} IST"
    return f"Prices as of {fmt(as_of)} {when} (TradingView) · Issue & listing prices adjusted for splits/bonuses"


def fy_of(d):
    y = d.year if d.month >= 4 else d.year - 1
    return f"{y}-{str(y + 1)[-2:]}"


def listing_date(r):
    """(date, tentative). A tentative date carries a "T" badge, or is blank with only ~ListingDate filled in."""
    raw = r.get("Listing Date") or ""
    m = re.search(r"\d{1,2}-[A-Za-z]{3}-\d{4}", raw)
    if m:
        return pdate(m.group(0)), ">T<" in raw
    try:
        return date.fromisoformat((r.get("~ListingDate") or "")[:10]), True
    except ValueError:
        return None, True


def fetch_chittorgarh():
    today = date.today()
    periods = {(today.month, today.year, fy_of(today))}
    if today.month in (4, 5):                     # keep last FY's late listings visible after the FY rolls over
        prev = today - timedelta(days=62)
        periods.add((prev.month, prev.year, fy_of(prev)))
    rows = []
    for kind in ("mainboard", "sme"):
        for m, y, fy in periods:
            j = requests.get(CHITTOR_API.format(m=m, y=y, fy=fy, kind=kind), headers=CHITTOR_HEAD, timeout=30).json()
            if (j.get("totalPages") or 1) > 1:
                raise RuntimeError(f"Chittorgarh {kind} list is paginated; updater must page")
            for r in j.get("reportTableData") or []:
                cell = r.get("Company", "")
                link = re.search(r"<a [^>]*>(.*?)</a>", cell, re.S)
                name = re.sub(r"<.*?>", "", link.group(1) if link else cell).strip()
                name = re.sub(r"\s*\(.*IPO\)\s*$", "", name)           # "(Oravel Stays (OYO) IPO)"-style aliases
                name = re.sub(r"\bLtd\.$", "Ltd", name.strip())
                ld, tentative = listing_date(r)
                band = re.findall(r"[\d.]+", re.sub(r"<.*?>", "", r.get("Issue Price (Rs.)") or ""))
                rows.append({
                    "company": name, "category": "Mainboard" if kind == "mainboard" else "SME",
                    "listingAt": re.sub(r"<.*?>", "", r.get("Listing at") or "").strip(),
                    "open": pdate(re.sub(r"<.*?>", "", r.get("Opening Date") or "").strip()),
                    "close": pdate(re.sub(r"<.*?>", "", r.get("Closing Date") or "").strip()),
                    "listing": ld,
                    "tentative": tentative,
                    "price": float(band[-1]) if band else None,
                    "symbol": (r.get("~nse_symbol") or "").strip(), "bseCode": str(r.get("~bse_script_code") or "").strip(),
                })
    return rows


def add_workdays(d, n):
    while n:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def same_ipo_short_name(d, c, want):
    """Chittorgarh sometimes shortens a name ("Paptech Corp Ltd" -> "Paptech IPO"). Accept the shorter name
    only when the issue price is equal and the listing dates are within 10 days."""
    have = norm_tokens(d["company"])
    n = min(len(have), len(want))
    if not n or have[:n] != want[:n] or not c["price"] or abs((d.get("issuePrice") or 0) - c["price"]) >= 0.01:
        return False
    ld = c["listing"] or (add_workdays(c["close"], 3) if c["close"] else None)
    have_ld = pdate(d.get("listingDate"))
    return bool(ld and have_ld and abs((have_ld - ld).days) <= 10)


def find(data, c):
    full = norm_tokens(c["company"])
    want = full[:2]
    cands = [d for d in data if d["category"] == c["category"] and norm_tokens(d["company"])[:2] == want]
    if not cands:
        cands = [d for d in data if d["category"] == c["category"] and same_ipo_short_name(d, c, full)]
    # data spans several years (2025 rows kept): try Upcoming rows first, then the most recent listing
    cands.sort(key=lambda d: (d.get("status") != "Upcoming", -(pdate(d.get("listingDate")) or date.min).toordinal()))
    if len(cands) > 1 and c["price"]:
        cands = [d for d in cands if abs((d.get("issuePrice") or 0) - c["price"]) < 0.01] or cands
    if not cands:
        for k in ("symbol", "bseCode"):
            if c[k]:
                cands = [d for d in data if d.get(k) == c[k]]
                if cands:
                    break
    return cands[0] if cands else None


def go_live(row, c, tv, went_live, owner):
    """Listing day reached: switch to Listed, take symbol/code from Chittorgarh, listing open = first daily bar open."""
    row["symbol"] = row["symbol"] or c["symbol"]
    row["bseCode"] = row["bseCode"] or c["bseCode"]
    if c["listingAt"]:
        row["listingAt"] = c["listingAt"]
    row["listingDate"] = fmt(c["listing"])
    sym, ex = tv.where(row)
    df = tv.bars(sym, ex, n=10) if sym else None
    # TradingView sometimes shows a pre-listing placeholder bar (open = close = issue price) a day or two
    # before the real listing, so look for the listing-day bar itself instead of trusting the first bar.
    day = [i for i, t in enumerate(df.index) if t.date() == c["listing"]] if df is not None else []
    if not day:
        owner.append(f"{row['company']}: listed {fmt(c['listing'])} but no TradingView listing-day bar "
                     f"({ex}:{sym}) - left as Upcoming")
        return False
    lo = round(float(df.open.iloc[day[0]]), 2)
    row.update(status="Listed", listOpenPrice=lo, cmp=round(float(df.close.iloc[-1]), 2))
    row["pctChange"] = round((row["cmp"] / lo - 1) * 100, 2)
    went_live.append(f"{row['company']} ({ex}:{sym}) list open ₹{lo:g}")
    return True


def list_due(data, tv):
    """Price runs: Upcoming rows whose listing date has arrived get listed now, not at 16:00.
    Chittorgarh is only called when such a row exists (it supplies the new NSE symbol / BSE code)."""
    today = date.today()
    due = [d for d in data if d.get("status") == "Upcoming" and (pdate(d.get("listingDate") or "") or date.max) <= today]
    if not due:
        return
    went_live, owner, moved = [], [], []
    by_row = {}
    for c in fetch_chittorgarh():
        if c["listing"] and c["listing"] > today:      # listing postponed: correct the date now, not at 16:00
            row = find(data, c)
            if row is not None and row in due:
                moved.append(f"{row['company']}: listingDate {row['listingDate']} -> {fmt(c['listing'])}")
                row["listingDate"] = fmt(c["listing"])
                due = [d for d in due if d is not row]
            continue
        if c["listing"] and not c["tentative"] and c["listing"] <= today:
            row = find(data, c)
            if row is not None and row in due:
                by_row[id(row)] = c
    for d in due:
        c = by_row.get(id(d))
        if c is None:
            owner.append(f"{d['company']}: due to list {d['listingDate']} but Chittorgarh has no confirmed listing yet")
        else:
            go_live(d, c, tv, went_live, owner)
    if moved:
        log.info("listing dates corrected: %d%s", len(moved), "".join("\n    " + i for i in moved))
    log.info("listing today: %d of %d%s", len(went_live), len(due), "".join("\n    " + i for i in went_live))
    if owner:
        log.warning("NEEDS OWNER:%s", "".join("\n    " + o for o in owner))


def update_upcoming(data, tv):
    today = date.today()
    rows = fetch_chittorgarh()
    log.info("chittorgarh: %d rows", len(rows))
    added, changed, went_live, owner = [], [], [], []
    for c in rows:
        if EXCLUDE.search(c["company"]):
            continue
        listed_now = c["listing"] and not c["tentative"] and c["listing"] <= today
        upcoming = not listed_now and c["open"] is not None
        row = find(data, c)
        if upcoming and row is not None and row.get("status") == "Listed" \
                and (pdate(row["listingDate"]) or date.max) < c["open"]:
            row = None                     # name clash with an older listed company, not the same IPO

        if upcoming:
            if not c["price"]:
                owner.append(f"{c['company']}: upcoming but no price band yet - not added")
                continue
            ld = c["listing"] or (add_workdays(c["close"], 3) if c["close"] else None)
            ld_s = fmt(ld) if ld else "TBA"
            if row is None:
                data.append({"company": c["company"], "symbol": "", "bseCode": "", "listingAt": c["listingAt"] or "SME (TBA)",
                             "listingDate": ld_s, "issuePrice": c["price"], "listOpenPrice": None, "cmp": None,
                             "pctChange": None, "subSector": "", "industry": "", "sector": "",
                             "category": c["category"], "status": "Upcoming"})
                added.append(f"{c['company']} ({c['category']}, lists {ld_s}, ₹{c['price']:g})")
                owner.append(f"{c['company']}: new upcoming row - sector/industry/sub-sector needed")
            elif row.get("status") == "Upcoming":
                diff = {}
                if c["listingAt"] and row["listingAt"] != c["listingAt"]:
                    diff["listingAt"] = c["listingAt"]
                if c["listing"] and row["listingDate"] != ld_s:
                    diff["listingDate"] = ld_s
                if c["price"] and row["issuePrice"] != c["price"]:
                    diff["issuePrice"] = c["price"]
                if diff:
                    changed.append(f"{row['company']}: " + ", ".join(f"{k} {row[k]} -> {v}" for k, v in diff.items()))
                    row.update(diff)

        elif listed_now and row is not None and row.get("status") == "Upcoming":
            go_live(row, c, tv, went_live, owner)

    for s, items in (("added", added), ("updated", changed), ("now listed", went_live)):
        log.info("upcoming %s: %d%s", s, len(items), "".join("\n    " + i for i in items))
    if owner:
        log.warning("NEEDS OWNER:%s", "".join("\n    " + o for o in owner))


def publish(mode):
    """Commit the refreshed page and push it, so GitHub Pages (nexusequity.github.io/ipo) shows the new data."""
    import subprocess
    git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, timeout=120)
    if not (ROOT / ".git").exists():
        log.warning("not a git repo - skipping GitHub push")
        return
    git("add", HTML.name, BSE_MAP.name)
    if git("diff", "--cached", "--quiet").returncode == 0:
        log.info("github: nothing changed, no push")
        return
    msg = f"data: {'prices' if mode == 'prices' else 'IPO check'} {datetime.now():%d-%b-%Y %H:%M} IST"
    c = git("commit", "-m", msg)
    p = git("push", "origin", "HEAD")
    if c.returncode or p.returncode:
        log.warning("NEEDS OWNER - GitHub push failed: %s %s", c.stderr.strip(), p.stderr.strip())
    else:
        log.info("github: pushed (%s)", msg)


def main():
    args = sys.argv[1:]
    mode = args[0] if args else "prices"
    dry = "--dry-run" in args
    LOG.parent.mkdir(exist_ok=True)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.FileHandler(LOG, encoding="utf-8"), logging.StreamHandler(sys.stdout)])
    log.info("==== run: %s%s ====", mode, " (dry)" if dry else "")
    try:
        text, data = load()
        tv = TV()
        if mode == "prices":
            try:
                list_due(data, tv)
            except Exception:
                log.exception("listing-day check failed - prices still refreshed")
            footer = refresh_prices(data, tv, mode)
        elif mode == "ipos":
            update_upcoming(data, tv)
            footer = None                       # price footer belongs to the price runs
        else:
            sys.exit(f"unknown mode {mode!r}: use 'prices' or 'ipos'")
        tv.save_map(dry)
        save(text, data, mode, footer, dry)
        log.info("done: %s", footer or "IPO check")
        if not dry and "--no-push" not in args:
            publish(mode)
    except Exception:
        log.exception("run failed - HTML left unchanged")
        sys.exit(1)


if __name__ == "__main__":
    main()
