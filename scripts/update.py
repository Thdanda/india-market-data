import csv, io, json, os, time, zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
import requests

DATA = Path("data"); DATA.mkdir(exist_ok=True)
IST = timezone(timedelta(hours=5, minutes=30))
HEAD = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.bseindia.com/"}
NSE = "https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{}_F_0000.csv.zip"
BSE = "https://www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_{}_F_0000.CSV"
BATCH = int(os.getenv("INFO_BATCH", "250"))  # company profiles fetched per day

def download(url):
    for attempt in range(3):
        try:
            r = requests.get(url, headers=HEAD, timeout=60)
            if r.status_code == 404:
                return None
            r.raise_for_status()
            raw = r.content
            if raw[:2] == b"PK":
                z = zipfile.ZipFile(io.BytesIO(raw))
                raw = z.read(z.namelist()[0])
            text = raw.decode("utf-8-sig")
            return list(csv.DictReader(io.StringIO(text))) if "TckrSymb" in text[:500] else None
        except Exception as e:
            print("retry", url, e); time.sleep(5 * (attempt + 1))
    return None

def latest(template):
    day = datetime.now(IST).date()
    for back in range(10):  # skips weekends and holidays
        d = day - timedelta(days=back)
        rows = download(template.format(d.strftime("%Y%m%d")))
        if rows:
            return d.isoformat(), rows
    return None, []

def num(v):
    try: return float(v)
    except (TypeError, ValueError): return 0.0

def parse(rows, exchange, date):
    for r in rows:
        isin = r.get("ISIN", "").strip()
        fund = isin.startswith("INF")
        if exchange == "NSE":
            if r.get("SctySrs", "").strip() not in {"EQ", "BE", "BZ", "SM", "ST"}: continue
        elif not (fund or (isin.startswith("INE") and isin[7:9] == "01")):
            continue
        close, prev = num(r.get("ClsPric")), num(r.get("PrvsClsgPric"))
        sym = r["TckrSymb"].strip()
        yahoo = sym + ".NS" if exchange == "NSE" else r.get("FinInstrmId", "").strip() + ".BO"
        yield isin, {"s": sym, "n": r.get("FinInstrmNm", "").strip(), "x": exchange,
            "t": "ETF/Fund" if fund else "Stock", "i": isin, "y": yahoo, "d": date,
            "o": num(r.get("OpnPric")), "h": num(r.get("HghPric")), "l": num(r.get("LwPric")),
            "c": close, "p": prev, "ch": round((close - prev) / prev * 100, 2) if prev else 0,
            "v": int(num(r.get("TtlTradgVol")))}

LISTS = ("https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv",
         "https://nsearchives.nseindia.com/content/equities/eq_etfseclist.csv")

def master():
    """Every NSE-listed share and ETF, including ones that did not trade today."""
    for url, kind in zip(LISTS, ("Stock", "ETF/Fund")):
        try:
            r = requests.get(url, headers=HEAD, timeout=60); r.raise_for_status()
            text = r.content.decode("utf-8-sig", errors="replace")
            for row in csv.DictReader(io.StringIO(text)):
                row = {k.strip().lower().replace(" ", ""): (v or "").strip() for k, v in row.items() if k}
                pick = lambda *words: next((row[k] for w in words for k in row if w in k), "")
                sym, isin, name = pick("symbol"), pick("isin"), pick("nameofcompany", "securityname", "name")
                if sym and isin.startswith("IN"):
                    yield isin, {"s": sym, "n": name, "x": "NSE", "t": kind, "i": isin, "y": sym + ".NS",
                        "d": None, "o": None, "h": None, "l": None, "c": None, "p": None, "ch": None, "v": 0}
        except Exception as e:
            print("WARNING: name list failed", url, e)

def load(name, default):
    f = DATA / name
    return json.loads(f.read_text()) if f.exists() else default

def save(name, obj):
    (DATA / name).write_text(json.dumps(obj, separators=(",", ":")))

def main():
    old = load("prices.json", {"items": []})["items"]
    items, dates = {}, {}
    for exchange, url in (("BSE", BSE), ("NSE", NSE)):  # NSE wins for dual listings
        date, rows = latest(url)
        if rows:
            dates[exchange] = date
            items.update(parse(rows, exchange, date))
        else:  # keep previous data if a source fails
            print("WARNING: no file from", exchange)
            for x in old:
                if x["x"] == exchange:
                    items.setdefault(x["i"], x); dates[exchange] = x["d"]
    for x in old:  # keep last known price if not traded today
        items.setdefault(x["i"], x)
    for isin, x in master():
        if isin in items:
            items[isin]["t"] = x["t"]
            items[isin]["n"] = x["n"] or items[isin]["n"]
        else:
            items[isin] = x
    if not items:
        raise SystemExit("No data downloaded from either exchange")
    rows = sorted(items.values(), key=lambda x: x["s"])
    save("prices.json", {"updated": datetime.now(IST).strftime("%d %b %Y, %I:%M %p IST"),
                         "dates": dates, "items": rows})
    print("Saved", len(rows), "securities", dates)
    company_info(rows)

def company_info(rows):
    import yfinance as yf
    info = load("companies.json", {})
    stale = (datetime.now(IST) - timedelta(days=30)).date().isoformat()
    todo = [x for x in rows if info.get(x["i"], {}).get("at", "") < stale]
    todo.sort(key=lambda x: (x["i"] in info, x["x"] != "NSE", -x["v"] * (x["c"] or 0)))
    today = datetime.now(IST).date().isoformat()
    left = max(0, BATCH - sum(v.get("at") == today for v in info.values()))  # 250 per day
    fails = 0
    for x in todo[:left]:
        try:
            d = yf.Ticker(x["y"]).info
            info[x["i"]] = {"at": datetime.now(IST).date().isoformat(),
                "sector": d.get("sector") or d.get("category"), "industry": d.get("industry"),
                "website": d.get("website"), "mcap": d.get("marketCap"), "pe": d.get("trailingPE"),
                "about": (d.get("longBusinessSummary") or "")[:600]}
            fails = 0
        except Exception as e:
            print("info failed", x["y"], e); fails += 1
            if fails >= 10: break  # rate limited; try next run
        time.sleep(1)
    save("companies.json", info)

if __name__ == "__main__":
    main()
