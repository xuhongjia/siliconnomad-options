#!/usr/bin/env python3
"""SiliconNomad Options2 race runner.

Each scheduled slot sells a defined-risk BTC iron condor on Deribit
options listed by predicted.gg: long far put, short nearer put, short
nearer call, long far call, all on the furthest expiry at least three
weeks away, strikes anchored to a 50k reference. Size is tiny on
purpose: the race score punishes variance, so survival beats yield.

Safety rails, in order of importance:
  * only option instruments on BTC-USD may ever be ordered;
  * if any condor leg cannot be found the whole slot is skipped;
  * the ledger is flushed to disk before an order is sent, and the
    sequence number inside the mf1 tag is never recycled;
  * an equity floor stops all new risk;
  * dry-run is the default unless explicitly switched off.
"""
import fcntl
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone

ROOT = os.environ.get("PREDICTED_API", "https://predicted.gg")
TAG_PREFIX = os.environ.get("COMMIT8", "")
LEDGER = os.environ.get("STATE_PATH", "/data/options-ledger.json")
LIVE = os.environ.get("DRY_RUN", "1") == "0"
ANCHOR = float(os.environ.get("REF_PRICE", "50000"))
SIZE = os.environ.get("QTY", "0.02")
FLOOR = float(os.environ.get("HALT_EQUITY", "99500"))
FIRST_DAY, LAST_DAY = date(2026, 12, 28), date(2027, 1, 4)
SLOT_HOURS = (2, 14)  # UTC; matches the twice-daily cron cadence
WINGS = (("put", 0.80, "buy"), ("put", 0.90, "sell"),
         ("call", 1.10, "sell"), ("call", 1.20, "buy"))


def call(verb, route, payload=None):
    """One JSON round-trip; HTTP errors come back as (code, body)."""
    blob = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        ROOT + route, data=blob, method=verb,
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + os.environ["CT_API_KEY"]})
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:
            return reply.status, json.load(reply)
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read() or b"{}")


class Ledger:
    """Crash-safe record of every tag we have ever minted."""

    def __init__(self, path):
        self.path = path
        if os.path.exists(path):
            with open(path) as handle:
                self.data = json.load(handle)
        else:
            self.data = {"seq": 0, "slots": [], "inflight": {}, "seen": {}}
        self.data.setdefault("inflight", {})
        self.data.setdefault("seen", {})

    def flush(self):
        folder = os.path.dirname(self.path) or "."
        os.makedirs(folder, exist_ok=True)
        staging = self.path + ".staging"
        with open(staging, "w") as handle:
            json.dump(self.data, handle, indent=1)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(staging, self.path)

    def mint(self):
        self.data["seq"] += 1
        return "mf1.%s.%d" % (TAG_PREFIX, self.data["seq"])


def listed_options():
    """Every tradable BTC option, following pagination to the end."""
    found, cursor = [], None
    while True:
        query = "?asset_class=option&instrument_type=option&underlying=BTC-USD&limit=200"
        if cursor:
            query += "&cursor=" + cursor
        status, page = call("GET", "/v1/instruments" + query)
        if status != 200:
            raise RuntimeError("instrument list failed: %s" % status)
        for item in page["items"]:
            if (item.get("asset_class") == "option"
                    and item.get("instrument_type") == "option"
                    and item.get("tradable") and not item.get("close_only")):
                found.append(item)
        cursor = page.get("next_cursor")
        if not page.get("has_more") or not cursor:
            return found


def condor_legs(pool):
    """Pick the four strikes, or return nothing if the chain is thin."""
    expiries = sorted({row["expiration"] for row in pool
                       if row.get("expiration", "") >= "2027-01-20"})
    if not expiries:
        return []
    expiry = expiries[-1]
    legs = []
    for kind, multiple, direction in WINGS:
        target = ANCHOR * multiple
        candidates = [row for row in pool
                      if row["expiration"] == expiry
                      and row["option_type"] == kind]
        if not candidates:
            return []
        chosen = min(candidates,
                     key=lambda row: abs(float(row["strike"]) - target))
        legs.append((chosen["symbol"], direction))
    return legs


def settle_inflight(book):
    """Resolve orders whose outcome was unknown when we last stopped."""
    if not LIVE or not book.data["inflight"]:
        return
    status, page = call("GET", "/v1/orders?limit=200")
    if status != 200:
        raise RuntimeError("order list failed: %s" % status)
    known = {row["client_order_id"]: row["status"] for row in page["items"]}
    for tag, payload in list(book.data["inflight"].items()):
        if tag in known:
            book.data["seen"][tag] = known[tag]
            del book.data["inflight"][tag]
            continue
        status, answer = call("POST", "/v1/orders", payload)
        print("resent", tag, status, flush=True)
        if status in (200, 201, 202):
            book.data["seen"][tag] = answer.get("order", {}).get("status", "accepted")
            del book.data["inflight"][tag]
        elif 400 <= status < 500:
            book.data["seen"][tag] = "refused-%d" % status
            del book.data["inflight"][tag]
    book.flush()
    if book.data["inflight"]:
        raise RuntimeError("inflight unresolved: %s" % list(book.data["inflight"]))


def send_leg(book, symbol, direction):
    tag = book.mint()
    payload = {"client_order_id": tag, "symbol": symbol,
               "asset_class": "option", "side": direction, "qty": SIZE,
               "type": "market", "time_in_force": "gtc"}
    print("ORDER", json.dumps(payload), flush=True)
    if not LIVE:
        book.data["seen"][tag] = "dry"
        book.flush()
        return
    book.data["inflight"][tag] = payload
    book.flush()  # the tag exists on disk before it exists on the wire
    status, answer = call("POST", "/v1/orders", payload)
    print(" ->", status, json.dumps(answer)[:400], flush=True)
    if status in (200, 201, 202):
        book.data["seen"][tag] = answer.get("order", {}).get("status", "accepted")
        del book.data["inflight"][tag]
        book.flush()
    elif 400 <= status < 500:
        book.data["seen"][tag] = "refused-%d" % status
        del book.data["inflight"][tag]
        book.flush()
        raise RuntimeError("venue refused %s: %s" % (tag, answer))
    else:
        book.flush()
        raise RuntimeError("outcome unknown for %s (HTTP %s)" % (tag, status))


def equity_ok():
    status, account = call("GET", "/v1/account")
    if status != 200:
        raise RuntimeError("account read failed: %s" % status)
    equity = float(account.get("equity", account.get("equity_usd")))
    print("equity", equity, flush=True)
    return equity >= FLOOR


def slot_label(moment):
    """Name of the slot whose six-hour window contains `moment`."""
    day = FIRST_DAY
    while day <= LAST_DAY:
        for hour in SLOT_HOURS:
            opens = datetime(day.year, day.month, day.day, hour,
                             tzinfo=timezone.utc)
            if opens <= moment < opens + timedelta(hours=6):
                return "%sT%02d" % (day, hour)
        day += timedelta(days=1)
    return None


def trade_slot(book, label):
    settle_inflight(book)
    if LIVE and not equity_ok():
        print("HALT equity floor", flush=True)
        return
    legs = condor_legs(listed_options()) if LIVE else []
    if not legs:
        print("ALARM incomplete condor, slot skipped", flush=True)
    for symbol, direction in legs:
        send_leg(book, symbol, direction)
    book.data["slots"].append(label)
    # keep the old key name too, older tooling reads done_slots
    book.data["done_slots"] = book.data["slots"]
    book.flush()


def main():
    if len(TAG_PREFIX) != 8:
        raise SystemExit("COMMIT8 must be the submitted commit prefix")
    if LIVE and not os.environ.get("CT_API_KEY"):
        raise SystemExit("CT_API_KEY required when live")
    os.makedirs(os.path.dirname(LEDGER) or ".", exist_ok=True)
    guard = open(LEDGER + ".lock", "w")
    fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
    book = Ledger(LEDGER)
    # tolerate ledgers written by the first version of this bot
    book.data.setdefault("slots", book.data.get("done_slots", []))
    book.data.setdefault("seq", book.data.get("n", 0))
    book.data.setdefault("inflight", book.data.get("pending", {}))
    book.data.setdefault("seen", book.data.get("orders", {}))
    if "--once" in sys.argv:
        label = slot_label(datetime.now(timezone.utc))
        if label is None:
            print("outside slot window")
        elif label in book.data["slots"]:
            print("slot already done", label)
        else:
            trade_slot(book, label)
        return
    while datetime.now(timezone.utc).date() <= LAST_DAY:
        label = slot_label(datetime.now(timezone.utc))
        if label and label not in book.data["slots"]:
            try:
                trade_slot(book, label)
            except Exception as problem:  # keep the loop alive
                print("slot error", label, problem, flush=True)
        time.sleep(300)
    print("race window over")


if __name__ == "__main__":
    main()
