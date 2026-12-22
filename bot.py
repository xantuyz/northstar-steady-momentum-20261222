"""Live race bot for predicted-crypto-race-02 (runs on the entrant's VM).

Objective: MPPM(gamma=10) over the two UTC calendar-day splits
(2026-12-21 remainder + 2026-12-22). Gamma 10 punishes variance hard, so
the bot trades for two small, consistent, net-positive splits rather than
one big swing:

  * long-only spot BTC/ETH, total exposure capped near a third of equity
  * entries only with trend + momentum agreement (EMA50 1h, 6h momentum,
    RSI guard), sized in tranches so fills accumulate without churn
  * per-split stop at -0.35% (flatten, sit out the split), profit lock
    once a split is +0.30%, half-trim at +0.60%
  * flatten before each split closes so the split return is locked in
  * small round-trip fallback so the >=10 window-fills gate is met even
    if the trend never offers an entry

Every race order is tagged mf1.<commit8>.<n> with n persisted in the
state file before the order is sent; a retry reuses the same id, which
the venue treats idempotently. Without COMMIT8 set the bot only watches
and places nothing.
"""

import json
import math
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
STATE_PATH = os.environ.get("BOT_STATE", "bot-state.json")
COMMIT8 = os.environ.get("COMMIT8", "").strip()
RACE_END = datetime(2026, 12, 22, 21, 15, tzinfo=timezone.utc)
SPLIT1_FLATTEN = datetime(2026, 12, 21, 23, 50, tzinfo=timezone.utc)
SPLIT2_FLATTEN = datetime(2026, 12, 22, 20, 45, tzinfo=timezone.utc)
SYMBOLS = ("BTC-USD", "ETH-USD")
WEIGHTS = {"BTC-USD": 0.62, "ETH-USD": 0.38}
STOP_SPLIT = -0.0035
LOCK_ARM = 0.0030
LOCK_FLOOR = 0.0005
TRIM_AT = 0.0060


def log(msg):
    print(f"[{datetime.now(timezone.utc).isoformat()}] {msg}", flush=True)


def load_state():
    if os.path.exists(STATE_PATH):
        with open(STATE_PATH) as fh:
            return json.load(fh)
    return {"n": 0, "fills": 0, "split_open": {}, "stopped": {},
            "trimmed": {}, "pending": None, "fallback_sell_at": 0,
            "last_signal": 0, "split1_return": None}


def save_state(state):
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(state, fh, indent=1)
    os.replace(tmp, STATE_PATH)


def http_json(url, key=None, payload=None, method=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method or ("POST" if data else "GET"))
    req.add_header("Accept", "application/json")
    req.add_header("User-Agent", "northstar-steady-momentum/1.0")
    if data:
        req.add_header("Content-Type", "application/json")
    if key:
        req.add_header("Authorization", "Bearer " + key)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


class Venue:
    def __init__(self, key):
        self.key = key

    def account(self):
        return http_json(API + "/v1/account", key=self.key)

    def positions(self):
        doc = http_json(API + "/v1/positions", key=self.key)
        items = doc.get("items", []) if isinstance(doc, dict) else doc
        out = {}
        for item in items or []:
            out[item["symbol"]] = {
                "qty": float(item.get("qty") or 0),
                "mark": float(item["mark_price"]) if item.get("mark_price") else None,
            }
        return out

    def order(self, payload):
        return http_json(API + "/v1/orders", key=self.key, payload=payload)


def candles(symbol, granularity, count):
    """Hourly/15m closes from Coinbase, oldest first; Binance as fallback."""
    try:
        doc = http_json(
            f"https://api.exchange.coinbase.com/products/{symbol}/candles"
            f"?granularity={granularity}")
        rows = sorted(doc, key=lambda r: r[0])[-count:]
        return [float(r[4]) for r in rows]
    except Exception as exc:
        log(f"coinbase candles {symbol} failed ({exc}); trying binance vision")
    pair = symbol.replace("-USD", "USDT")
    interval = "1h" if granularity == 3600 else "15m"
    doc = http_json(
        f"https://data-api.binance.vision/api/v3/klines?symbol={pair}"
        f"&interval={interval}&limit={count}")
    return [float(r[4]) for r in doc]


def ema(values, span):
    k = 2 / (span + 1)
    acc = values[0]
    for v in values[1:]:
        acc = v * k + acc * (1 - k)
    return acc


def rsi(values, period=14):
    gains, losses = [], []
    for prev, cur in zip(values, values[1:]):
        delta = cur - prev
        gains.append(max(delta, 0.0))
        losses.append(max(-delta, 0.0))
    avg_gain = sum(gains[-period:]) / period
    avg_loss = sum(losses[-period:]) / period
    if avg_loss == 0:
        return 100.0
    return 100 - 100 / (1 + avg_gain / avg_loss)


def signal(symbol):
    """Return (score, price): +1 trend up, 0 neutral, -1 trend down."""
    hourly = candles(symbol, 3600, 80)
    price = hourly[-1]
    trend_up = price > ema(hourly, 50)
    momentum6 = price / hourly[-7] - 1
    momentum1 = price / hourly[-2] - 1
    strength = rsi(hourly)
    if trend_up and momentum6 > 0.001 and 42 <= strength <= 72:
        return 1, price
    if (not trend_up and momentum6 < -0.001) or strength > 78:
        return -1, price
    if momentum6 > 0.002 and momentum1 > 0:
        return 1, price
    return 0, price


class Bot:
    def __init__(self):
        with open(os.environ["PREDICTED_CREDS"]) as fh:
            self.venue = Venue(json.load(fh)["api_key"])
        self.state = load_state()
        if not COMMIT8:
            log("COMMIT8 unset: watch-only mode, no race orders will be placed")

    def place(self, symbol, side, qty):
        """Send one tagged market order; counter persisted before sending."""
        if not COMMIT8:
            log(f"watch-only: would {side} {qty} {symbol}")
            return False
        if self.state.get("pending"):
            payload = self.state["pending"]
        else:
            self.state["n"] += 1
            payload = {
                "client_order_id": f"mf1.{COMMIT8}.{self.state['n']}",
                "symbol": symbol, "asset_class": "crypto", "side": side,
                "type": "market", "qty": qty, "time_in_force": "gtc",
            }
            self.state["pending"] = payload
            save_state(self.state)
        try:
            accepted = self.venue.order(payload)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode()[:300]
            log(f"order {payload['client_order_id']} rejected HTTP {exc.code}: {body}")
            self.state["pending"] = None
            save_state(self.state)
            return False
        order = accepted.get("order") or {}
        filled = float(order.get("filled_qty") or 0)
        if filled > 0:
            self.state["fills"] += 1
        log(f"{payload['client_order_id']} {payload['side']} {payload['qty']} "
            f"{payload['symbol']} status={order.get('status')} filled={filled} "
            f"fills_total={self.state['fills']}")
        self.state["pending"] = None
        save_state(self.state)
        return filled > 0

    def flatten(self, positions, reason):
        for symbol in SYMBOLS:
            qty = positions.get(symbol, {}).get("qty", 0.0)
            if qty > 0:
                log(f"flatten {symbol} ({reason})")
                self.place(symbol, "sell", f"{qty:.8f}".rstrip("0").rstrip("."))

    def target_exposure(self, scores, day):
        btc, eth = scores["BTC-USD"], scores["ETH-USD"]
        if btc > 0 and eth > 0:
            target = 0.32
        elif btc > 0:
            target = 0.20
        elif btc == 0 and eth > 0:
            target = 0.10
        else:
            target = 0.0
        if day == "2026-12-22" and self.state.get("split1_return") is not None:
            target *= 0.75 if self.state["split1_return"] > 0 else 0.5
        return target

    def rebalance(self, equity, positions, prices, scores, day):
        target_total = self.target_exposure(scores, day)
        for symbol in SYMBOLS:
            price = prices[symbol]
            held = positions.get(symbol, {}).get("qty", 0.0) * price
            want = equity * target_total * WEIGHTS[symbol] if scores[symbol] >= 0 else 0.0
            if scores[symbol] < 0:
                want = 0.0
            gap = want - held
            if gap > 800:
                step = max(gap / 3, 800)  # tranche in; each step is a fill
                qty = step / price
                self.place(symbol, "buy", f"{qty:.6f}")
            elif gap < -800:
                sell_value = min(-gap, held) if want == 0 else min(-gap / 2, held)
                qty = sell_value / price
                held_qty = positions.get(symbol, {}).get("qty", 0.0)
                qty = min(qty, held_qty)
                if qty * price > 300:
                    self.place(symbol, "sell", f"{qty:.6f}")

    def fallback_fills(self, now, equity, positions, prices):
        """Guarantee the fills gate with tiny round trips if entries lag."""
        checkpoints = [
            (datetime(2026, 12, 22, 6, 0, tzinfo=timezone.utc), 6),
            (datetime(2026, 12, 22, 14, 0, tzinfo=timezone.utc), 10),
            (datetime(2026, 12, 22, 18, 0, tzinfo=timezone.utc), 12),
        ]
        need = any(now >= when and self.state["fills"] < floor
                   for when, floor in checkpoints)
        if not need:
            return
        if now.timestamp() < self.state.get("fallback_sell_at", 0):
            return
        btc_qty = positions.get("BTC-USD", {}).get("qty", 0.0)
        if btc_qty * prices["BTC-USD"] < 600:
            log("fallback fill: buy $700 BTC")
            if self.place("BTC-USD", "buy", f"{700 / prices['BTC-USD']:.6f}"):
                self.state["fallback_sell_at"] = now.timestamp() + 600
                save_state(self.state)
        else:
            sell_qty = min(btc_qty, 700 / prices["BTC-USD"])
            log("fallback fill: sell $700 BTC")
            self.place("BTC-USD", "sell", f"{sell_qty:.6f}")

    def step(self):
        now = datetime.now(timezone.utc)
        if now >= RACE_END:
            log("race window over; bot idle")
            return False
        account = self.venue.account()
        equity = float(account["equity"])
        positions = self.venue.positions()
        day = now.strftime("%Y-%m-%d")
        if day not in self.state["split_open"]:
            self.state["split_open"][day] = equity
            if day == "2026-12-22" and "2026-12-21" in self.state["split_open"]:
                open1 = self.state["split_open"]["2026-12-21"]
                self.state["split1_return"] = equity / open1 - 1
            save_state(self.state)
            log(f"split {day} open equity {equity:.2f}")
        split_ret = equity / self.state["split_open"][day] - 1
        exposure = sum(p["qty"] * (p["mark"] or 0) for p in positions.values()) / equity
        log(f"equity={equity:.2f} split_ret={split_ret:+.4%} exposure={exposure:.1%} "
            f"fills={self.state['fills']} n={self.state['n']}")

        flatten_at = SPLIT1_FLATTEN if day == "2026-12-21" else SPLIT2_FLATTEN
        if now >= flatten_at:
            if exposure > 0.001:
                self.flatten(positions, "split close lock-in")
            self.state["stopped"][day] = "split-close"
            save_state(self.state)
            return True
        if self.state["stopped"].get(day):
            return True
        if split_ret <= STOP_SPLIT and exposure > 0.001:
            self.flatten(positions, f"split stop {split_ret:+.3%}")
            self.state["stopped"][day] = "stop"
            save_state(self.state)
            return True
        if split_ret >= LOCK_ARM and self.state.get("lock_armed") != day:
            self.state["lock_armed"] = day
            save_state(self.state)
            log(f"profit lock armed for {day} at {split_ret:+.3%}")
        if (self.state.get("lock_armed") == day and split_ret <= LOCK_FLOOR
                and exposure > 0.001):
            self.flatten(positions, "profit lock floor")
            self.state["stopped"][day] = "lock"
            save_state(self.state)
            return True
        if (split_ret >= TRIM_AT and exposure > 0.05
                and not self.state["trimmed"].get(day)):
            for symbol in SYMBOLS:
                qty = positions.get(symbol, {}).get("qty", 0.0)
                if qty > 0:
                    self.place(symbol, "sell", f"{qty / 2:.6f}")
            self.state["trimmed"][day] = True
            save_state(self.state)
            return True

        if now.timestamp() - self.state["last_signal"] >= 900:
            self.state["last_signal"] = now.timestamp()
            save_state(self.state)
            scores, prices = {}, {}
            for symbol in SYMBOLS:
                scores[symbol], prices[symbol] = signal(symbol)
            log(f"signals {scores} prices {prices}")
            self.rebalance(equity, positions, prices, scores, day)
            positions = self.venue.positions()
            self.fallback_fills(now, equity, positions, prices)
        return True

    def run(self):
        while True:
            try:
                if not self.step():
                    return
            except Exception as exc:
                log(f"step error: {exc!r}")
            time.sleep(60)


if __name__ == "__main__":
    Bot().run()
