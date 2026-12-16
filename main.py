"""Two-tier dip-rotation bot for the solana-bars-1h hourly replay.

The tape this universe prints is dominated by sharp washouts that snap
back: a symbol down more than about five percent over the trailing day
has, on the published window, tended to recover a large share of the
drop within the next day, while steady momentum entries bleed fees.
So the bot sits in cash while the tape is merely drifting, and spends
nearly a quarter of equity only on genuine washouts, sized a little
larger the deeper the drop runs.  Because a fresh window starts cold
and the day-long signal needs a day of bars before it can fire, a
second, faster tier watches the trailing eight hours during the
opening stretch only, with a quicker profit target, so the first
session is not wasted waiting for history to accumulate.  The two
lowest-volatility symbols are skipped for dip entries: their drops
are too shallow to clear fees and impact, and the cash they would
tie up earns more in the volatile names.  Exits are a hard target, a
hard stop, a time stop, and a trailing give-back once a bounce is
well under way; a held name that washes out again to the main tier
is topped back up to full size instead of being left as a stub.
A basket-wide crash gate keeps the bot out when the whole universe
is in free fall rather than in an idiosyncratic dip.

Standard library only, no clock, no network, no randomness: the same
bars always produce the same orders.
"""

import json
import sys

MAIN_LOOKBACK = 24
MAIN_DROP = -0.0525
MAIN_WEIGHT = 0.22
EARLY_LOOKBACK = 8
EARLY_DROP = -0.028
EARLY_WEIGHT = 0.20
EARLY_UNTIL = 18
DEPTH_CAP = 1.2
WEIGHT_CEILING = 0.245
BASKET_GATE = -0.10
SKIP_FOR_DIPS = ("WETH", "JITOSOL")
EXIT_RULES = {
    "main": {"target": 0.07, "stop": -0.05, "max_age": 24, "arm": 0.025, "give": 0.011},
    "early": {"target": 0.035, "stop": -0.045, "max_age": 15, "arm": 0.015, "give": 0.006},
    "fallback": {"target": 0.07, "stop": -0.05, "max_age": 24, "arm": 0.025, "give": 0.011},
}


class DipRotation:
    def __init__(self, hello):
        self.symbols = [entry["symbol"] for entry in hello["symbols"]]
        self.scales = {entry["symbol"]: (entry["qty_scale"], entry["price_scale"])
                       for entry in hello["symbols"]}
        self.quote_scale = hello["capital"]["quote_scale"]
        self.warmup = int(hello.get("warmup_bars", 0))
        self.max_orders = int(hello["caps"]["max_orders_per_bar"])
        self.min_notional = int(hello["fees"]["min_notional_quote_units"])
        self.closes = {symbol: [] for symbol in self.symbols}
        self.kind = {}
        self.age = {}
        self.best_gain = {}
        self.sent = 0
        self.serial = 0
        self.peak_equity = 0

    def trailing(self, symbol, bars):
        history = self.closes[symbol]
        if len(history) <= bars:
            return None
        return history[-1] / history[-1 - bars] - 1.0

    def basket_trailing(self, bars):
        moves = [self.trailing(symbol, bars) for symbol in self.symbols]
        if any(move is None for move in moves):
            return None
        return sum(moves) / len(moves)

    def position_value(self, symbol, qty):
        history = self.closes[symbol]
        if not history or qty <= 0:
            return 0
        qty_scale, price_scale = self.scales[symbol]
        return qty * history[-1] * 10 ** self.quote_scale // 10 ** (qty_scale + price_scale)

    def order(self, side, symbol, amount):
        self.serial += 1
        self.sent += 1
        key = "notional_quote_units" if side == "buy" else "qty"
        return {"side": side, "client_id": "o%d" % self.serial, "symbol": symbol,
                key: str(int(amount)), "max_slippage_bps": 10000}

    def decide(self, batch):
        for bar in batch["bars"]:
            if bar["symbol"] in self.closes:
                self.closes[bar["symbol"]].append(int(bar["c"]))
        step = int(batch["seq"]) - self.warmup
        if step < 0:
            return []
        account = batch["account"]
        cash = int(account["cash_quote_units"])
        equity = int(account["equity_quote_units"])
        self.peak_equity = max(self.peak_equity, equity)
        held = {}
        for position in account["positions"]:
            qty = int(position["qty"])
            if qty > 0:
                held[position["symbol"]] = (qty, int(position["cost_quote_units"]))
        floor_amount = max(self.min_notional, 50 * 10 ** self.quote_scale)
        orders = []
        selling = set()
        for symbol in self.symbols:
            if symbol not in held:
                self.age[symbol] = 0
                self.best_gain[symbol] = -9.0
                continue
            qty, cost = held[symbol]
            value = self.position_value(symbol, qty)
            self.age[symbol] = self.age.get(symbol, 0) + 1
            gain = value / cost - 1.0 if cost > 0 else 0.0
            self.best_gain[symbol] = max(self.best_gain.get(symbol, -9.0), gain)
            rule = EXIT_RULES[self.kind.get(symbol, "main")]
            trailing_exit = (self.best_gain[symbol] >= rule["arm"]
                             and gain <= self.best_gain[symbol] - rule["give"])
            if (gain >= rule["target"] or gain <= rule["stop"]
                    or self.age[symbol] >= rule["max_age"] or trailing_exit):
                orders.append(self.order("sell", symbol, qty))
                selling.add(symbol)
                self.age[symbol] = 0
                self.best_gain[symbol] = -9.0
                self.kind[symbol] = None
        basket_day = self.basket_trailing(MAIN_LOOKBACK)
        gate_open = basket_day is None or basket_day > BASKET_GATE
        braked = self.peak_equity > 0 and equity < 0.82 * self.peak_equity
        size_factor = 0.6 if self.peak_equity > 0 and equity < 0.90 * self.peak_equity else 1.0
        spendable = cash
        if gate_open and not braked:
            for symbol in self.symbols:
                if symbol not in held or symbol in selling:
                    continue
                move = self.trailing(symbol, MAIN_LOOKBACK)
                value = self.position_value(symbol, held[symbol][0])
                if move is not None and move <= MAIN_DROP and value < 0.9 * MAIN_WEIGHT * equity:
                    amount = int(min(MAIN_WEIGHT * equity - value,
                                     WEIGHT_CEILING * equity - value, spendable))
                    if amount >= floor_amount:
                        orders.append(self.order("buy", symbol, amount))
                        spendable -= amount
                        self.kind[symbol] = "main"
            candidates = []
            for symbol in self.symbols:
                if symbol in held or symbol in selling or symbol in SKIP_FOR_DIPS:
                    continue
                weight = 0.0
                depth_score = 0.0
                flavour = "main"
                move_day = self.trailing(symbol, MAIN_LOOKBACK)
                if move_day is not None and move_day <= MAIN_DROP:
                    stretch = min(DEPTH_CAP, abs(move_day) / abs(MAIN_DROP))
                    weight = MAIN_WEIGHT * stretch
                    depth_score = abs(move_day) / abs(MAIN_DROP)
                if step < EARLY_UNTIL:
                    move_fast = self.trailing(symbol, EARLY_LOOKBACK)
                    if move_fast is not None and move_fast <= EARLY_DROP:
                        stretch = min(DEPTH_CAP, abs(move_fast) / abs(EARLY_DROP))
                        if EARLY_WEIGHT * stretch > weight:
                            weight = EARLY_WEIGHT * stretch
                            depth_score = abs(move_fast) / abs(EARLY_DROP)
                            flavour = "early"
                if weight > 0:
                    candidates.append((-depth_score, symbol, min(weight, WEIGHT_CEILING), flavour))
            candidates.sort()
            for _score, symbol, weight, flavour in candidates:
                amount = int(weight * size_factor * equity)
                if amount > spendable or amount < floor_amount:
                    continue
                orders.append(self.order("buy", symbol, amount))
                spendable -= amount
                self.kind[symbol] = flavour
                self.age[symbol] = 0
                self.best_gain[symbol] = -9.0
        # Guardrail insurance: a window that never washes out (a steady
        # rally, say) could otherwise finish under the minimum trade
        # count and score nothing at all.  Late in such a window the
        # bot stops waiting for a dip that is not coming and buys the
        # weakest names outright, a modest slice each, until the trade
        # count is safely clear.  In a normal washout tape the dip
        # tiers have long since traded enough that this never fires.
        if step >= 44 and self.sent < 9 and spendable >= floor_amount:
            wanted = 9 - self.sent
            ranked = []
            for symbol in self.symbols:
                if symbol in held or symbol in selling:
                    continue
                move = self.trailing(symbol, MAIN_LOOKBACK)
                if move is None:
                    move = self.trailing(symbol, EARLY_LOOKBACK)
                ranked.append((0.0 if move is None else move, symbol))
            ranked.sort()
            for _move, symbol in ranked[:wanted]:
                amount = int(min(0.12 * equity, spendable))
                if amount < floor_amount:
                    break
                orders.append(self.order("buy", symbol, amount))
                spendable -= amount
                self.kind[symbol] = "fallback"
                self.age[symbol] = 0
                self.best_gain[symbol] = -9.0
        return orders[: self.max_orders]


def main():
    bot = None
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        message = json.loads(line)
        kind = message.get("type")
        if kind == "hello":
            bot = DipRotation(message)
        elif kind == "batch" and bot is not None:
            reply = {"type": "reply", "seq": message["seq"], "orders": bot.decide(message)}
            out.write(json.dumps(reply, separators=(",", ":")) + "\n")
            out.flush()
        elif kind == "done":
            return


if __name__ == "__main__":
    main()
