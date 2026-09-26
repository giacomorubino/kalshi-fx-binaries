# Kalshi API Notes

Practical reference for the Kalshi trading API, covering the parts that are not
obvious from the documentation. Every item here was verified against production
and cost real debugging time.

Base URL: `https://api.elections.kalshi.com`
(`https://external-api.kalshi.com` also works and serves identical data.)

---

## 1. Authentication (RSA-PSS)

Credentials are an **API key ID** plus an **RSA private key** created in account
settings. Each request is signed:

```python
message   = f"{timestamp_ms}{METHOD}{path}"
signature = base64(RSA_PSS_SHA256_sign(message))    # salt length = digest length
```

Headers:

| Header | Value |
|---|---|
| `KALSHI-ACCESS-KEY` | the key ID |
| `KALSHI-ACCESS-SIGNATURE` | base64 signature |
| `KALSHI-ACCESS-TIMESTAMP` | the same millisecond timestamp that was signed |

**The query string is NOT signed.** Sign only the path up to `?`. Signing the
full URL fails every request with `INCORRECT_API_KEY_SIGNATURE` — and the error
is indistinguishable from a wrong key, which makes it easy to misdiagnose.

**Key ID and private key are a matched pair.** Crossing two pairs returns
`401 INCORRECT_API_KEY_SIGNATURE`. Verified matrix:

| Key ID | Private key | Result |
|---|---|---|
| read-only ID | read-only key | 200 OK |
| read-only ID | read-write key | 401 |
| trading ID | read-only key | 401 |
| trading ID | read-write key | 200 OK |

**Clock skew matters.** The signed timestamp is validated, so a badly wrong
system clock produces auth failures that look like bad credentials.

**A trading key is a strict superset of a read-only key** — it returns 200 on all
portfolio and market-data endpoints. Keeping a separate read-only key is a
safety measure (research code cannot transmit an order), not a functional
requirement.

---

## 2. Order entry — the v1 endpoint is dead

```
POST /trade-api/v2/portfolio/orders          -> 410 deprecated_v1_order_endpoint
POST /trade-api/v2/portfolio/events/orders   -> correct
```

The path still says `v2` but the endpoint is gone. It returns:

```json
{"error":{"code":"deprecated_v1_order_endpoint","message":"Please switch to the V2 endpoints"}}
```

Cancel:

```
DELETE /trade-api/v2/portfolio/events/orders/{order_id}?market_ticker=<TICKER>
```

The `market_ticker` query parameter is **required**. A successful cancel returns
`{"order_id":..., "reduced_by":"<qty>", "ts_ms":...}` — `reduced_by` confirms the
quantity actually pulled, and is worth asserting on.

---

## 3. The order API is YES-centric — there is no `no` side

The only sides are `bid` (buy YES) and `ask` (sell YES). **Buying NO is selling
YES:**

```
buy YES at P   ->  side = "bid",  price = P
buy NO  at P   ->  side = "ask",  price = 1 - P
```

Confirm the outcome after the fact: fills and orders carry an `outcome_side`
field which correctly reports `"no"`, along with both `no_price_dollars` and
`yes_price_dollars`. Always assert on `outcome_side` after placing a NO order —
an inverted side buys the exact opposite contract.

`src/kalshi_client.py` wraps this in `order(ticker, "YES"|"NO", price_cents, count)`.

---

## 4. Prices and counts are fixed-point dollar STRINGS

```json
{"count": "52.00", "price": "0.8100"}     // correct
{"count": 52,      "price": 0.81}         // rejected
```

Counts carry 2 decimals, prices 2 to 4. Note that counts are genuinely
fractional in practice — a partial maker fill produced a position of exactly
`15.71` contracts.

Full create-order body:

```json
{
  "ticker": "KXUSDCHFAW-26SEP25-0.8250",
  "client_order_id": "<uuid4>",
  "side": "ask",
  "count": "52.00",
  "price": "0.8100",
  "time_in_force": "good_till_canceled",
  "self_trade_prevention_type": "taker_at_cross",
  "post_only": false,
  "reduce_only": false,
  "subaccount": 0,
  "exchange_index": 0
}
```

`time_in_force` accepts `good_till_canceled`, `fill_or_kill`,
`immediate_or_cancel`.

---

## 5. The orderbook has no ask side

`GET /trade-api/v2/markets/{ticker}/orderbook` returns:

```json
{"orderbook_fp": {
  "yes_dollars": [["0.1700","30.00"], ["0.8600","100.00"]],
  "no_dollars":  [["0.0600","130.00"]]
}}
```

**Both lists are bids.** There is no ask list. Derive asks by crossing:

```
best_yes_bid = max(yes_dollars)   ->  no_ask  = 1 - best_yes_bid
best_no_bid  = max(no_dollars)    ->  yes_ask = 1 - best_no_bid
```

Misreading these as bid/ask pairs makes every spread look inverted. `Kalshi.quote()`
returns `(yes_bid, yes_ask, no_bid, no_ask)` correctly.

Entries are unsorted — sort before taking a best price.

---

## 6. Market summary fields are unreliable

On quiet markets, `yes_bid`, `no_ask`, `volume`, `volume_24h`, `open_interest`
and `last_price` all return **`null` while a real two-sided book exists**. During
the recorded cycle every one of eight actively-quoted markets reported
`last_price: null` and `volume: null`.

**Always pull `/orderbook` for live prices.** Never use the markets-list summary
fields for valuation, and do not infer "no market" from a null.

The `/markets/trades` endpoint also returned rows with `yes_price: null` and
`count: null`, so it was not usable for reconstructing traded prices either.

---

## 7. Resting orders reserve no collateral

Balance moves **only on fill**. A resting order commits nothing, so
`balance_dollars` overstates deployable cash whenever orders are working. Track
committed capital yourself:

```
free = balance - sum(limit_price * remaining_count for resting orders)
```

Cancelling orders therefore releases nothing — the balance does not change.

---

## 8. Fees are taker-only

Approximately `0.07 * contracts * P * (1 - P)`, charged on taker fills only.
Observed maker fills: `fee_cost: 0.000000`, every time.

Worked examples from `data/fills.csv`:

| Fill | Contracts | Price | Taker | Fee |
|---|---|---|---|---|
| USDCHF >0.825 | 52 | 14c | yes | $0.4383 |
| USDCHF >0.825 | 15.71 | 19c | **no** | **$0.0000** |
| GBPUSD >1.337 | 31 | 32c | **no** | **$0.0000** |
| GBPUSD >1.335 | 16 | 21c | yes | $0.1859 |

The formula is from Kalshi's published documentation and matched observed fills
closely; it has not been exhaustively verified across the price range.

---

## 9. Settlement

`GET /trade-api/v2/portfolio/settlements` returns, per market:

| Field | Meaning |
|---|---|
| `market_result` | `"yes"` or `"no"` — how the market resolved |
| `revenue` | payout **in cents** (`2500` = $25.00) |
| `yes_count_fp` / `no_count_fp` | contracts held on each side |
| `settled_time` | ISO timestamp |

A NO position wins when `market_result == "no"`. Settlement landed ~40 minutes
after the 21:00 UTC close in the recorded cycle (`21:35` to `21:41`). Settled
positions disappear from `/portfolio/positions` and `portfolio_value` returns to
`0`.

---

## 10. Miscellaneous

- **Ticker format:** `KX<PAIR>AW-<YYMMMDD>-<strike>`, e.g.
  `KXUSDCHFAW-26SEP25-0.8250`. The `AW` suffix denotes the weekly series; there
  are also `AD` (daily), `AH` (hourly) and `15M` series, usually with no open
  markets.
- **Finding markets:** `GET /series?category=Financials` then
  `GET /markets?series_ticker=<SERIES>&status=open`. Several near-identical
  legacy series exist per pair (`GBPUSD`, `KXGBPUSD`, `KXGBPUSDH`, ...) with no
  open markets — filter by `status=open` and check `close_time`.
- **Strike ladders can be internally inconsistent.** On thin books the implied
  probabilities are frequently non-monotonic — e.g. `>1.329` bid 12c while
  `>1.331` bid 41c, which is impossible since the lower strike is strictly more
  likely. These are stale one-sided quotes. Do not infer spot from such a ladder.
- **Both API hosts work** and return identical data.
