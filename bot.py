#!/usr/bin/env python3
"""SiliconNomad Options: predicted.gg paper options race bot (stdlib only).

Strategy: BTC iron condor on Deribit every slot, latest listed expiry at
least 20 days out, strikes at 0.80/0.90/1.10/1.20 x REF_PRICE (env,
default 50000), qty 0.02 per leg. Defined risk, theta-positive, small
size for MPPM(gamma=10). Slots UTC 02:00 and 14:00,
2026-12-28..2027-01-04. Asset purity: asset_class=option,
instrument_type=option, underlying BTC-USD only; incomplete legs skip
the slot, never substitute. Every race order is tagged mf1.<commit8>.<n>
where commit8 is the first 8 chars of the submitted repo commit; code
freezes after that commit.

Order state machine: pending record persisted BEFORE the POST (atomic
state file + flock), n never reused, uncertain outcomes reconciled by
client_order_id against GET /v1/orders. Equity circuit breaker halts
new orders below HALT_EQUITY. Dry-run unless DRY_RUN=0 and CT_API_KEY set.
"""
import fcntl, json, os, sys, time, urllib.request, urllib.error
from datetime import datetime, timezone, date, timedelta
from decimal import Decimal, InvalidOperation

API = os.environ.get("PREDICTED_API", "https://predicted.gg")
MODE = os.environ.get("MODE", "options")
HANDLE = os.environ.get("HANDLE", "siliconnomad-options2")
COMMIT8 = os.environ.get("COMMIT8", "")
DRY = os.environ.get("DRY_RUN", "1") != "0"
STATE = os.environ.get("STATE_PATH") or (
    f"/data/state-{MODE}-{HANDLE}{'-dry' if DRY else ''}.json")
QTY = os.environ.get("QTY", "0.02")
REF_PRICE = float(os.environ.get("REF_PRICE", "50000"))
HALT_EQUITY = Decimal(os.environ.get("HALT_EQUITY", "99500"))
START, END = date(2026, 12, 28), date(2027, 1, 4)
SLOTS = [(d, h) for d in (START + timedelta(i) for i in range((END - START).days + 1))
         for h in (2, 14)]

def call(method, path, body=None):
    req = urllib.request.Request(API + path, method=method,
        data=json.dumps(body).encode() if body else None,
        headers={"Authorization": f"Bearer {os.environ['CT_API_KEY']}",
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")

def load_state():
    if not os.path.exists(STATE):
        return {"n": 0, "done_slots": [], "pending": {}, "orders": {}}
    with open(STATE) as f:
        s = json.load(f)  # corrupt state raises; never silently reset n
    s.setdefault("pending", {}); s.setdefault("orders", {})
    return s

def save_state(s):
    d = os.path.dirname(STATE) or "."
    os.makedirs(d, exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(s, f, indent=1); f.flush(); os.fsync(f.fileno())
    os.replace(tmp, STATE)

def instruments():
    out, cursor = [], None
    while True:
        q = "?asset_class=option&instrument_type=option&underlying=BTC-USD&limit=200"
        if cursor: q += f"&cursor={cursor}"
        code, d = call("GET", "/v1/instruments" + q)
        if code != 200: raise RuntimeError(f"instruments {code}: {d}")
        out += [i for i in d["items"] if i.get("asset_class") == "option"
                and i.get("instrument_type") == "option" and i.get("tradable")
                and not i.get("close_only")]
        cursor = d.get("next_cursor")
        if not d.get("has_more") or not cursor: return out

def pick_condor(pool):
    exps = sorted({i["expiration"] for i in pool
                   if i.get("expiration", "") >= "2027-01-20"})
    if not exps: return []
    exp = exps[-1]
    def nearest(opt, target):
        cands = [i for i in pool if i["expiration"] == exp
                 and i["option_type"] == opt]
        return min(cands, key=lambda i: abs(float(i["strike"]) - target)) if cands else None
    legs = [(nearest("put", REF_PRICE * 0.80), "buy"),
            (nearest("put", REF_PRICE * 0.90), "sell"),
            (nearest("call", REF_PRICE * 1.10), "sell"),
            (nearest("call", REF_PRICE * 1.20), "buy")]
    if any(i is None for i, _ in legs): return []
    return [(i["symbol"], side) for i, side in legs]

def reconcile(state):
    if DRY or not state["pending"]: return
    code, d = call("GET", "/v1/orders?limit=200")
    if code != 200: raise RuntimeError(f"reconcile orders {code}")
    seen = {o["client_order_id"]: o for o in d.get("items", [])}
    for cid, body in list(state["pending"].items()):
        if cid in seen:
            state["orders"][cid] = seen[cid]["status"]
            del state["pending"][cid]
            print("reconciled", cid, seen[cid]["status"], flush=True)
        else:
            code, d = call("POST", "/v1/orders", body)
            print("resent pending", cid, code, flush=True)
            if code in (200, 201, 202):
                state["orders"][cid] = d.get("order", {}).get("status", "accepted")
                del state["pending"][cid]
            elif 400 <= code < 500:
                state["orders"][cid] = f"rejected-{code}"
                del state["pending"][cid]
    save_state(state)
    if state["pending"]:
        raise RuntimeError(f"unresolved pending orders: {list(state['pending'])}")

def place(state, symbol, side):
    state["n"] += 1
    cid = f"mf1.{COMMIT8}.{state['n']}"
    body = {"client_order_id": cid, "symbol": symbol, "asset_class": "option",
            "side": side, "qty": QTY, "type": "market", "time_in_force": "gtc"}
    print("ORDER", json.dumps(body), flush=True)
    if DRY:
        state["orders"][cid] = "dry_run"; save_state(state); return {"dry_run": True}
    state["pending"][cid] = body
    save_state(state)  # persist BEFORE POST
    code, d = call("POST", "/v1/orders", body)
    print(" ->", code, json.dumps(d)[:500], flush=True)
    if code in (200, 201, 202):
        state["orders"][cid] = d.get("order", {}).get("status", "accepted")
        del state["pending"][cid]; save_state(state); return d
    if 400 <= code < 500:
        state["orders"][cid] = f"rejected-{code}"
        del state["pending"][cid]; save_state(state)
        raise RuntimeError(f"order refused {code}: {d}")
    save_state(state)
    raise RuntimeError(f"order outcome unknown {code}, pending {cid}")

def check_equity():
    code, acct = call("GET", "/v1/account")
    if code != 200: raise RuntimeError(f"account {code}: {acct}")
    raw = acct.get("equity", acct.get("equity_usd"))
    try: eq = Decimal(str(raw))
    except (InvalidOperation, TypeError): raise RuntimeError(f"equity unparseable: {raw!r}")
    if not eq.is_finite(): raise RuntimeError(f"equity not finite: {raw!r}")
    print("equity", eq, flush=True)
    return eq >= HALT_EQUITY

def run_slot(state, slot_id):
    reconcile(state)
    if not DRY and not check_equity():
        print("HALT: equity below floor, no new orders", flush=True); return
    pool = instruments() if not DRY else []
    legs = pick_condor(pool) if pool else []
    if not legs:
        print("ALARM: no condor legs, slot skipped (no substitutes)", flush=True)
    for sym, side in legs:
        place(state, sym, side)  # leg failure raises: stop the slot
    state["done_slots"].append(slot_id); save_state(state)

def current_slot(now):
    for d, h in SLOTS:
        when = datetime(d.year, d.month, d.day, h, tzinfo=timezone.utc)
        if when <= now < when + timedelta(hours=6):
            return f"{d}T{h:02d}"
    return None

def main():
    assert MODE == "options", MODE
    assert len(COMMIT8) == 8, "COMMIT8 must be final repo commit first 8 chars"
    if not DRY: assert os.environ.get("CT_API_KEY"), "CT_API_KEY env required"
    os.makedirs(os.path.dirname(STATE) or ".", exist_ok=True)
    lock = open(STATE + ".lock", "w")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    state = load_state()
    if "--once" in sys.argv:
        slot = current_slot(datetime.now(timezone.utc))
        if not slot: print("outside slot window, nothing to do"); return
        if slot in state["done_slots"]: print("slot done", slot); return
        run_slot(state, slot); return
    while True:
        now = datetime.now(timezone.utc)
        slot = current_slot(now)
        if slot and slot not in state["done_slots"]:
            try: run_slot(state, slot)
            except Exception as e: print("slot error", slot, e, flush=True)
        if now.date() > END: print("race window over, exiting"); return
        time.sleep(300)

if __name__ == "__main__":
    main()
