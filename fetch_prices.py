#!/usr/bin/env python3
"""Ambil harga penutupan terakhir dari Yahoo Finance (cadangan: Stooq untuk simbol US) -> prices.json."""
import json, sys, time, datetime as dt, urllib.request, urllib.parse, csv, io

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
UA = {"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
      "Accept":"application/json,text/csv,*/*"}

try:
    from curl_cffi import requests as cr   # meniru TLS Chrome; Yahoo sering memblokir urllib dari IP datacenter (429)
except Exception:
    cr = None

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
    reg_end = ((m.get("currentTradingPeriod") or {}).get("regular") or {}).get("end")
    is_close = bool(reg_end and last_t >= reg_end - 60)
    ret5 = (last_c / before[-5][1] - 1) * 100 if len(before) >= 5 else None
    return dict(price=r2(last_c), prev=r2(prev), chg=r2(last_c-prev), pct=r2((last_c/prev-1)*100, 3),
                ret5_pct=r2(ret5, 3), asof_utc=dt.datetime.utcfromtimestamp(last_t).strftime("%Y-%m-%dT%H:%M:%SZ"),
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
                asof_utc=a["Date"]+"T21:00:00Z", tz="America/New_York", is_close=True, ccy="USD", src="stooq")

def main():
    print("curl_cffi:", "aktif" if cr is not None else "tidak ada (pakai urllib)", flush=True)
    out, errs = {}, []
    t0 = time.time(); yfail = 0; use_yahoo = True
    for sym, name in SYMS.items():
        if time.time() - t0 > 240:
            errs.append(f"{sym}: dilewati (batas waktu 240 dtk)"); continue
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
        d["name"] = name; out[sym] = d
        print(f"ok {sym} {d['price']} ({d['src']})", flush=True)
        time.sleep(0.3)
    now = dt.datetime.utcnow()
    doc = dict(fetched_at_utc=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
               fetched_at_wib=(now+dt.timedelta(hours=7)).strftime("%Y-%m-%d %H:%M WIB"),
               note="Harga dari Yahoo Finance (cadangan Stooq). is_close=false berarti harga intraday/berjalan, bukan close. Simbol yang gagal ada di errors.",
               ok=len(out), failed=len(errs), items=out, errors=errs)
    with open("prices.json","w",encoding="utf-8") as f: json.dump(doc, f, ensure_ascii=False, indent=1)
    print(f"ok={len(out)} failed={len(errs)}")
    for e in errs: print("GAGAL", e)
    # selalu exit 0 agar prices.json (termasuk daftar errors) tetap di-commit

if __name__ == "__main__": main()
