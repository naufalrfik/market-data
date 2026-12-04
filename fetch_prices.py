#!/usr/bin/env python3
"""Ambil harga dari Yahoo Finance (cadangan: Stooq untuk simbol US) -> prices.json + history/<tanggal WIB>.json.

Skema v2 (kompatibel dengan v1; semua field lama tetap ada):
- items[sym] tambahan: session_date, prev_date, sector (khusus top holding), flags, prev_snap/pct_snap (bila ada snapshot pembanding)
- top-level tambahan: schema, fresh_asia, asia_session_dates, flags, sectors, snapshot_prev
Opsi: --skip-if-fresh MENIT -> keluar tanpa mengubah apa pun bila prices.json sudah baru, lengkap, dan Asia sudah ter-update.
"""
import json, os, sys, time, glob, datetime as dt, urllib.request, urllib.parse, csv, io

SYMS = {
 # watchlist IDX
 "BBCA.JK":"BBCA","BBRI.JK":"BBRI","BMRI.JK":"BMRI","ANTM.JK":"ANTM",
 # watchlist + ETF AS
 "VTI":"VTI","VOO":"VOO","QQQ":"QQQ","AAPL":"AAPL","NVDA":"NVDA","SPY":"SPY",
 # indeks Indonesia + Asia
 "^JKSE":"IHSG","^N225":"Nikkei 225","^KS11":"Kospi","^HSI":"Hang Seng","000001.SS":"Shanghai",
 "^AXJO":"ASX 200","^STI":"STI","^TWII":"Taiex",
 # indeks AS, volatilitas
 "^GSPC":"S&P 500","^DJI":"Dow Jones","^IXIC":"Nasdaq Composite","^NDX":"Nasdaq-100","^RUT":"Russell 2000","^VIX":"VIX",
 # yield (Yahoo menyajikan dalam persen)
 "^IRX":"UST 3M","^FVX":"UST 5Y","^TNX":"UST 10Y","^TYX":"UST 30Y",
 # kurs
 "DX-Y.NYB":"DXY","USDIDR=X":"USD/IDR","EURUSD=X":"EUR/USD",
 # komoditas dan kripto
 "BZ=F":"Brent","CL=F":"WTI","GC=F":"Emas","SI=F":"Perak","HG=F":"Tembaga","NG=F":"Gas alam","BTC-USD":"Bitcoin",
 # sektor S&P 500 (ETF SPDR)
 "XLK":"Teknologi","XLC":"Komunikasi","XLY":"Consumer Discretionary","XLF":"Financials","XLV":"Health Care",
 "XLI":"Industrials","XLE":"Energi","XLP":"Consumer Staples","XLU":"Utilities","XLRE":"Real Estate","XLB":"Materials",
 # futures indeks AS
 "ES=F":"S&P 500 futures","NQ=F":"Nasdaq futures",
}

# Top holding per sektor (untuk driver sektor). NVDA dan AAPL sudah ada di SYMS di atas.
HOLDINGS = {
 "XLK": ["NVDA","AAPL","MSFT","AVGO"],
 "XLC": ["META","GOOGL","NFLX","DIS"],
 "XLY": ["AMZN","TSLA","HD","MCD"],
 "XLF": ["BRK-B","JPM","V","BAC"],
 "XLV": ["LLY","UNH","JNJ","ABBV"],
 "XLI": ["GE","CAT","RTX","UNP"],
 "XLE": ["XOM","CVX","COP"],
 "XLP": ["WMT","COST","PG","KO"],
 "XLU": ["NEE","SO","DUK"],
 "XLRE": ["PLD","AMT","EQIX","WELL"],
 "XLB": ["LIN","SHW","FCX","ECL"],
}
HNAMES = {
 "MSFT":"Microsoft","AVGO":"Broadcom","META":"Meta","GOOGL":"Alphabet","NFLX":"Netflix","DIS":"Disney",
 "AMZN":"Amazon","TSLA":"Tesla","HD":"Home Depot","MCD":"McDonald's","BRK-B":"Berkshire Hathaway B","JPM":"JPMorgan",
 "V":"Visa","BAC":"Bank of America","LLY":"Eli Lilly","UNH":"UnitedHealth","JNJ":"Johnson & Johnson","ABBV":"AbbVie",
 "GE":"GE Aerospace","CAT":"Caterpillar","RTX":"RTX","UNP":"Union Pacific","XOM":"Exxon Mobil","CVX":"Chevron",
 "COP":"ConocoPhillips","WMT":"Walmart","COST":"Costco","PG":"Procter & Gamble","KO":"Coca-Cola","NEE":"NextEra",
 "SO":"Southern Co","DUK":"Duke Energy","PLD":"Prologis","AMT":"American Tower","EQIX":"Equinix","WELL":"Welltower",
 "LIN":"Linde","SHW":"Sherwin-Williams","FCX":"Freeport-McMoRan","ECL":"Ecolab",
}
SECTOR_OF = {}
for _sec, _lst in HOLDINGS.items():
    for _s in _lst:
        SECTOR_OF.setdefault(_s, _sec)
        SYMS.setdefault(_s, HNAMES.get(_s, _s))

ASIA_CHECK = ["^N225", "^KS11", "^AXJO"]   # sudah buka sekitar 06:00-07:00 WIB
TIME_BUDGET = 420                          # detik
UA = {"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
      "Accept":"application/json,text/csv,*/*"}

try:
    from curl_cffi import requests as cr   # meniru TLS Chrome; Yahoo sering memblokir urllib dari IP datacenter (429)
except Exception:
    cr = None

def utcnow(): return dt.datetime.now(dt.timezone.utc)
def fts(ts, fmt): return dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime(fmt)

def get(url, tries=2):
    last = None
    for i in range(tries):
        try:
            if cr is not None:
                r = cr.get(url, impersonate="chrome", timeout=15, headers={"Accept":"application/json,text/csv,*/*"})
                if r.status_code != 200: raise RuntimeError(f"HTTP {r.status_code}")
                return r.text
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=12) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:
            last = e; time.sleep(1)
    raise last

def r2(x, n=4): return None if x is None else round(float(x), n)

def yahoo(sym):
    last = None
    for host in ("query1","query2"):
        url = f"https://{host}.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?range=1mo&interval=1d&includePrePost=false"
        try:
            j = json.loads(get(url, tries=1))
            res = j["chart"]["result"][0]
            break
        except Exception as e:
            last = e; res = None
    if res is None: raise last
    m = res["meta"]; ts = res.get("timestamp") or []
    cl = res["indicators"]["quote"][0].get("close") or []
    pts = [(t, c) for t, c in zip(ts, cl) if c is not None]
    if len(pts) < 2: raise ValueError("data kurang dari 2 hari")
    price = m.get("regularMarketPrice"); rt = m.get("regularMarketTime")
    off = m.get("gmtoffset") or 0
    if price is None or not rt: rt, price = pts[-1]
    today = (rt + off) // 86400
    before = [(t, c) for t, c in pts if (t + off) // 86400 < today]   # close sesi-sesi sebelum hari berjalan
    if not before: raise ValueError("tidak ada close sebelumnya")
    last_t, last_c = rt, price
    prev = before[-1][1]
    reg = (m.get("currentTradingPeriod") or {}).get("regular") or {}
    reg_end, reg_start = reg.get("end"), reg.get("start")
    # close = trade terakhir di ujung sesi, ATAU trade terakhir terjadi sebelum sesi berjalan dimulai
    # (Yahoo menggeser currentTradingPeriod ke sesi berikutnya setelah pasar tutup, jadi cek pertama saja salah)
    is_close = bool(reg_end and (last_t >= reg_end - 60 or (reg_start and last_t < reg_start)))
    ret5 = (last_c / before[-5][1] - 1) * 100 if len(before) >= 5 else None
    return dict(price=r2(last_c), prev=r2(prev), chg=r2(last_c-prev), pct=r2((last_c/prev-1)*100, 3),
                ret5_pct=r2(ret5, 3), asof_utc=fts(last_t, "%Y-%m-%dT%H:%M:%SZ"),
                session_date=fts(last_t + off, "%Y-%m-%d"), prev_date=fts(before[-1][0] + off, "%Y-%m-%d"),
                tz=m.get("exchangeTimezoneName"), is_close=is_close, ccy=m.get("currency"), src="yahoo")

def stooq(sym):
    if sym.startswith("^") or "=" in sym or "." in sym: raise ValueError("stooq hanya untuk ticker US")
    txt = get(f"https://stooq.com/q/d/l/?s={sym.lower()}.us&i=d", tries=1)
    rows = list(csv.DictReader(io.StringIO(txt)))
    rows = [r for r in rows if r.get("Close") not in (None, "", "null")]
    if len(rows) < 2: raise ValueError("stooq kosong")
    a, b = rows[-1], rows[-2]; c, p = float(a["Close"]), float(b["Close"])
    ret5 = (c / float(rows[-6]["Close"]) - 1) * 100 if len(rows) >= 6 else None
    return dict(price=r2(c), prev=r2(p), chg=r2(c-p), pct=r2((c/p-1)*100, 3), ret5_pct=r2(ret5, 3),
                asof_utc=a["Date"]+"T21:00:00Z", session_date=a["Date"], prev_date=b["Date"],
                tz="America/New_York", is_close=True, ccy="USD", src="stooq")

# ---------- snapshot harian dan validasi ----------
def is_loose(sym):
    """Instrumen hampir 24 jam (kurs, futures, kripto): 'prev' Yahoo paling rawan salah."""
    return sym.endswith("=F") or sym.endswith("=X") or sym == "BTC-USD" or sym == "DX-Y.NYB"

def load_prev_snapshot(today_wib):
    files = sorted(f for f in glob.glob("history/*.json") if os.path.basename(f)[:-5] < today_wib)
    if not files: return None, None
    try:
        with open(files[-1], encoding="utf-8") as f: return json.load(f), os.path.basename(files[-1])[:-5]
    except Exception:
        return None, None

def validate(sym, d, snap, gap_days):
    """Bandingkan dengan snapshot sebelumnya. Hanya memberi penanda (flags), tidak mengubah angka."""
    flags = []
    s = (snap or {}).get(sym)
    if not s or not s.get("p"): return flags
    d["prev_snap"] = s["p"]
    if s.get("c") and s.get("d") and s["d"] == d.get("prev_date") and not is_loose(sym):
        diff = abs(d["prev"] / s["p"] - 1) * 100
        if diff > 0.5:
            flags.append(f"prev_mismatch: prev Yahoo {d['prev']} vs close tersimpan {s['p']} ({s['d']}), selisih {diff:.2f}%")
    elif gap_days == 1:
        pct_snap = (d["price"] / s["p"] - 1) * 100
        d["pct_snap"] = r2(pct_snap, 3)
        lim = 2.5 if is_loose(sym) else 3.0
        if abs(d["pct"] - pct_snap) > lim:
            flags.append(f"pct_vs_snapshot: pct Yahoo {d['pct']}% vs perubahan dari snapshot kemarin {pct_snap:.2f}% (batas {lim}pp)")
    return flags

def asia_status(items, today_wib):
    dates = {s: (items.get(s) or {}).get("session_date") for s in ASIA_CHECK}
    ready = sum(1 for v in dates.values() if v == today_wib)
    return ready >= 2, dates

def main():
    args = sys.argv[1:]
    now = utcnow(); wib = now + dt.timedelta(hours=7); today_wib = wib.strftime("%Y-%m-%d")

    if "--skip-if-fresh" in args:
        try:
            mins = float(args[args.index("--skip-if-fresh") + 1])
            with open("prices.json", encoding="utf-8") as f: old = json.load(f)
            age = (now - dt.datetime.strptime(old["fetched_at_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)).total_seconds() / 60
            if age <= mins and old.get("fresh_asia") and old.get("failed", 1) == 0:
                print(f"prices.json baru ({age:.0f} menit), Asia ter-update, tidak ada gagal: dilewati"); return
        except Exception as e:
            print("cek kesegaran gagal, lanjut ambil data:", type(e).__name__, e)

    print("curl_cffi:", "aktif" if cr is not None else "tidak ada (pakai urllib)", flush=True)
    snap, snap_date = load_prev_snapshot(today_wib)
    gap_days = (dt.date.fromisoformat(today_wib) - dt.date.fromisoformat(snap_date)).days if snap_date else None
    out, errs, flags = {}, [], []
    t0 = time.time(); yfail = 0; use_yahoo = True
    for sym, name in SYMS.items():
        if time.time() - t0 > TIME_BUDGET:
            errs.append(f"{sym}: dilewati (batas waktu {TIME_BUDGET} dtk)"); continue
        try:
            if not use_yahoo: raise RuntimeError("yahoo dilewati setelah gagal beruntun")
            d = yahoo(sym); yfail = 0
        except Exception as e1:
            if use_yahoo:
                yfail += 1
                if yfail >= 6: use_yahoo = False; print("Yahoo gagal 6x beruntun, pindah ke cadangan", flush=True)
            print(f"yahoo gagal {sym}: {type(e1).__name__} {str(e1)[:100]}", flush=True)
            try:
                d = stooq(sym)
            except Exception as e2:
                errs.append(f"{sym}: yahoo={type(e1).__name__}:{str(e1)[:80]} stooq={type(e2).__name__}:{str(e2)[:60]}")
                continue
        d["name"] = name
        if sym in SECTOR_OF and sym not in ("XLK","XLC","XLY","XLF","XLV","XLI","XLE","XLP","XLU","XLRE","XLB"):
            d["sector"] = SECTOR_OF[sym]
        fl = validate(sym, d, snap, gap_days)
        if fl:
            d["flags"] = fl
            flags += [f"{sym}: {x}" for x in fl]
        out[sym] = d
        print(f"ok {sym} {d['price']} ({d['src']})" + (f"  FLAG {fl}" if fl else ""), flush=True)
        time.sleep(0.2)

    fresh_asia, asia_dates = asia_status(out, today_wib)
    doc = dict(schema=2,
               fetched_at_utc=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
               fetched_at_wib=wib.strftime("%Y-%m-%d %H:%M WIB"),
               note="Harga dari Yahoo Finance (cadangan Stooq). is_close=false berarti harga intraday/berjalan, bukan close. Simbol yang gagal ada di errors; selisih mencurigakan terhadap snapshot kemarin ada di flags.",
               ok=len(out), failed=len(errs),
               fresh_asia=fresh_asia, asia_session_dates=asia_dates, snapshot_prev=snap_date,
               flags=flags, sectors=HOLDINGS, items=out, errors=errs)
    with open("prices.json","w",encoding="utf-8") as f: json.dump(doc, f, ensure_ascii=False, indent=1)

    # snapshot ringkas per tanggal WIB (run kedua pada hari yang sama menimpa yang pertama)
    os.makedirs("history", exist_ok=True)
    compact = {s: {"p": v["price"], "c": v["is_close"], "t": v["asof_utc"], "d": v.get("session_date")} for s, v in out.items()}
    with open(os.path.join("history", f"{today_wib}.json"), "w", encoding="utf-8") as f:
        json.dump(compact, f, ensure_ascii=False, separators=(",", ":"))

    print(f"ok={len(out)} failed={len(errs)} fresh_asia={fresh_asia} flags={len(flags)} snapshot_prev={snap_date}")
    for e in errs: print("GAGAL", e)
    for x in flags: print("FLAG", x)
    # selalu exit 0 agar prices.json (termasuk daftar errors) tetap di-commit

if __name__ == "__main__": main()
