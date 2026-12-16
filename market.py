"""Fixed-source end-of-day prices. Never accept a URL or symbol from outside."""

import datetime as dt
import json
from pathlib import Path
import ssl
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPSHandler, HTTPRedirectHandler, Request
from zoneinfo import ZoneInfo

UTC = dt.timezone.utc
NY = ZoneInfo("America/New_York")
SYMBOLS = ("AAPL", "SPY")
BASE = "https://query1.finance.yahoo.com/v8/finance/chart/"
PUBLIC = {s: f"https://finance.yahoo.com/quote/{s}/history/" for s in SYMBOLS}
POLICY = "美元计价，只比较拆股可比的价格回报。组合与 SPY 均不计股息、现金利息和税项，无换汇。模拟指令在提交后首个完整共同交易日收盘撮合，扣除指令载明的美元费用。"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def client():
    ca = Path("/etc/ssl/cert.pem")
    return build_opener(
        NoRedirect(), HTTPSHandler(context=ssl.create_default_context(cafile=str(ca) if ca.is_file() else None))
    )


def now():
    return dt.datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def download():
    fetched = now()
    today = dt.datetime.fromisoformat(fetched.replace("Z", "+00:00")).astimezone(NY)
    out = {"retrieved_at": fetched, "policy": POLICY, "series": {}, "sources": PUBLIC}
    for sym in SYMBOLS:
        url = BASE + sym + "?" + urlencode({"range": "5y", "interval": "1d", "events": "splits,div"})
        with client().open(
            Request(url, headers={"User-Agent": "Mozilla/5.0 Investment Research"}), timeout=10
        ) as response:
            raw = response.read(2500001)
        if len(raw) > 2500000:
            raise ValueError("行情回复超过上限")
        r = json.loads(raw)["chart"]["result"][0]
        if (
            r["meta"]["symbol"] != sym
            or r["meta"]["currency"] != "USD"
            or r["meta"]["exchangeTimezoneName"] != "America/New_York"
        ):
            raise ValueError("行情标识或币种不匹配")
        splits = {}
        for event in r.get("events", {}).get("splits", {}).values():
            date = dt.datetime.fromtimestamp(event["date"], NY).date().isoformat()
            splits[date] = event["numerator"] / event["denominator"]
        entries = []
        factor = 1.0
        for stamp, close in reversed(list(zip(r["timestamp"], r["indicators"]["quote"][0]["close"]))):
            date = dt.datetime.fromtimestamp(stamp, NY).date()
            day = date.isoformat()
            # 16:20 NY is conservative on shortened trading days as well.
            complete = date < today.date() or date == today.date() and today.time() >= dt.time(16, 20)
            if close is not None and close > 0 and complete:
                entries.append([day, round(close * factor, 5), round(close, 5), splits.get(day, 1)])
            factor *= splits.get(day, 1)
        if len(entries) < 150 or len({r[0] for r in entries}) != len(entries):
            raise ValueError("可验证行情覆盖不足")
        out["series"][sym] = list(reversed(entries))
    return out


if __name__ == "__main__":
    output = Path(__file__).parent / "data" / "market.json"
    data = download()
    tmp = output.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":")))
    tmp.replace(output)
    print("Verified AAPL and SPY closes through", data["series"]["SPY"][-1][0])
