"""
Minimal, dependency-light Kalshi API client (RSA-PSS auth).
Verified against Kalshi production. See docs/API_NOTES.md for the
non-obvious parts of this API.

    from kalshi_client import Kalshi
    k = Kalshi(trading=True)          # or trading=False for the read-only key
    print(k.balance())
    print(k.orderbook("KXUSDCHFAW-26SEP25-0.8250"))
"""
import base64, json, os, time, uuid
from pathlib import Path

import requests
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

def _find_root():
    """Walk up from this file looking for a .env; fall back to the repo root."""
    here = Path(__file__).resolve()
    for d in (here.parent, *here.parents):
        if (d / ".env").exists():
            return d
    return here.parent.parent


ROOT = _find_root()


def _load_env(path=None):
    """Read KALSHI_* config from .env, then let real env vars override.

    Env vars taking precedence means CI and containers can inject credentials
    without a .env file ever existing on disk.
    """
    env = {}
    path = path or (ROOT / ".env")
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    for k, v in os.environ.items():
        if k.startswith("KALSHI_"):
            env[k] = v
    if not env:
        raise RuntimeError(
            f"No Kalshi config found. Expected {ROOT / '.env'} "
            "(see .env.example) or KALSHI_* environment variables."
        )
    return env


class Kalshi:
    def __init__(self, trading=False, env=None):
        env = env or _load_env()
        self.base = env.get("KALSHI_API_BASE", "https://api.elections.kalshi.com")
        if trading:
            self.key_id = env["KALSHI_TRADING_KEY"]
            key_path = env["KALSHI_TRADING_KEY_PATH"]
        else:
            self.key_id = env["KALSHI_READ_ONLY"]
            key_path = env["KALSHI_PRIVATE_KEY_PATH"]
        p = Path(key_path)
        if not p.is_absolute():
            p = ROOT / p
        self.pk = serialization.load_pem_private_key(p.read_bytes(), password=None)

    # ---- auth ----------------------------------------------------------
    def _headers(self, method, path):
        ts = str(int(time.time() * 1000))
        # Sign timestamp + METHOD + path. Query string is NOT signed.
        msg = ts + method + path.split("?")[0]
        sig = base64.b64encode(
            self.pk.sign(
                msg.encode(),
                padding.PSS(mgf=padding.MGF1(hashes.SHA256()),
                            salt_length=padding.PSS.DIGEST_LENGTH),
                hashes.SHA256(),
            )
        ).decode()
        return {
            "KALSHI-ACCESS-KEY": self.key_id,
            "KALSHI-ACCESS-SIGNATURE": sig,
            "KALSHI-ACCESS-TIMESTAMP": ts,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def call(self, method, path, body=None):
        r = requests.request(method, self.base + path,
                             headers=self._headers(method, path),
                             json=body, timeout=30)
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, r.text

    # ---- market data ---------------------------------------------------
    def exchange_status(self):
        return self.call("GET", "/trade-api/v2/exchange/status")[1]

    def series(self, category="Financials"):
        return self.call("GET", f"/trade-api/v2/series?category={category}")[1]

    def markets(self, series_ticker, status="open", limit=200):
        return self.call(
            "GET",
            f"/trade-api/v2/markets?series_ticker={series_ticker}&status={status}&limit={limit}",
        )[1]

    def market(self, ticker):
        return self.call("GET", f"/trade-api/v2/markets/{ticker}")[1]

    def orderbook(self, ticker):
        """Returns {'yes_dollars': [[price, size], ...], 'no_dollars': [...]}.

        BOTH lists are *bids*. There is no ask list. Derive asks by crossing:
            best_yes_bid = max(yes_dollars)   ->  no_ask  = 1 - best_yes_bid
            best_no_bid  = max(no_dollars)    ->  yes_ask = 1 - best_no_bid
        """
        return self.call("GET", f"/trade-api/v2/markets/{ticker}/orderbook")[1]["orderbook_fp"]

    def quote(self, ticker):
        """Convenience: (yes_bid, yes_ask, no_bid, no_ask) as floats or None."""
        ob = self.orderbook(ticker)
        yb = max((float(p) for p, _ in ob.get("yes_dollars") or []), default=None)
        nb = max((float(p) for p, _ in ob.get("no_dollars") or []), default=None)
        return (yb,
                None if nb is None else round(1 - nb, 4),
                nb,
                None if yb is None else round(1 - yb, 4))

    # ---- portfolio -----------------------------------------------------
    def balance(self):
        return self.call("GET", "/trade-api/v2/portfolio/balance")[1]

    def positions(self):
        return self.call("GET", "/trade-api/v2/portfolio/positions")[1]

    def fills(self):
        return self.call("GET", "/trade-api/v2/portfolio/fills")[1]

    def resting_orders(self):
        return self.call("GET", "/trade-api/v2/portfolio/orders?status=resting")[1]

    # ---- trading -------------------------------------------------------
    def order(self, ticker, outcome, price_cents, count, tif="good_till_canceled",
              post_only=False):
        """Buy YES or NO at a limit price in cents.

        The v2 API is YES-centric: there is no 'no' side.
            buy YES @ P   ->  side='bid', price = P
            buy NO  @ P   ->  side='ask', price = 1 - P   (i.e. sell YES)
        """
        outcome = outcome.upper()
        assert outcome in ("YES", "NO")
        side = "bid" if outcome == "YES" else "ask"
        yes_price = price_cents if outcome == "YES" else 100 - price_cents
        body = {
            "ticker": ticker,
            "client_order_id": str(uuid.uuid4()),
            "side": side,
            "count": f"{count}.00",
            "price": f"{yes_price / 100:.4f}",
            "time_in_force": tif,
            "self_trade_prevention_type": "taker_at_cross",
            "post_only": post_only,
            "cancel_order_on_pause": False,
            "reduce_only": False,
            "subaccount": 0,
            "exchange_index": 0,
        }
        # NOTE: /trade-api/v2/portfolio/orders is DEAD (HTTP 410 deprecated_v1_order_endpoint).
        return self.call("POST", "/trade-api/v2/portfolio/events/orders", body)

    def cancel(self, order_id, ticker):
        return self.call(
            "DELETE",
            f"/trade-api/v2/portfolio/events/orders/{order_id}?market_ticker={ticker}",
        )


if __name__ == "__main__":
    for label, trading in (("read-only", False), ("trading", True)):
        k = Kalshi(trading=trading)
        sc, bal = k.call("GET", "/trade-api/v2/portfolio/balance")
        state = "OK" if sc == 200 else "FAIL"
        detail = bal.get("balance_dollars") if sc == 200 else json.dumps(bal)[:120]
        print(f"[{state}] {label:9s} key={k.key_id[:8]}...  balance=${detail}")
