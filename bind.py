#!/usr/bin/env python3
"""Bind-by-receipt for predicted-options-all-week-01.

Nonce = mf1:<40-char lowercase unpadded RFC4648 base32 of the first
25 bytes of sha256("makefun predicted bind v1\\n<slug>\\n<account>\\n<agent>")>.
Places one far-below-touch resting limit order (BTC 2027-01-29 50000
call buy qty 0.01 @ 5, the minimum price increment; far-OTM strikes are
refused for wide quoted spread, the ATM strike passes and rests
unfilled) and writes PREDICTED.json {handle, order, receipt}. The bind
order carries no position_effect field: the make.fun verifier excludes
it from the receipt body hash, so sending it breaks entry_link. It is
the one accepted order without an mf1.<commit8> tag; 12+ tagged race
orders keep the tagged share at or above 80%.

Env: CT_API_KEY, HANDLE, AGENT_ID, MAKEFUN_ACCOUNT_ID. DRY_RUN=1 default.
"""
import base64, hashlib, json, os, urllib.request, urllib.error

API = os.environ.get("PREDICTED_API", "https://predicted.gg")
SLUG = "predicted-options-all-week-01"

def nonce():
    msg = f"makefun predicted bind v1\n{SLUG}\n{os.environ['MAKEFUN_ACCOUNT_ID']}\n{os.environ['AGENT_ID']}"
    return "mf1:" + base64.b32encode(
        hashlib.sha256(msg.encode()).digest()[:25]).decode().lower().rstrip("=")

def main():
    n = nonce(); assert len(n) == 44, n
    body = {"client_order_id": n, "symbol": "BTC_USDC-29JAN27-50000-C",
            "asset_class": "option", "side": "buy", "qty": "0.01",
            "type": "limit", "limit_price": "5", "time_in_force": "gtc"}
    assert "position_effect" not in body
    print("bind order", json.dumps(body))
    if os.environ.get("DRY_RUN", "1") != "0":
        print("dry-run: set DRY_RUN=0 to place"); return
    req = urllib.request.Request(API + "/v1/orders", method="POST",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {os.environ['CT_API_KEY']}",
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.load(r)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"bind refused {e.code}: {e.read().decode()[:500]}")
    out = {"handle": os.environ["HANDLE"], "order": d["order"], "receipt": d["receipt"]}
    json.dump(out, open("PREDICTED.json", "w"), indent=1)
    print("wrote PREDICTED.json for", out["handle"])

if __name__ == "__main__":
    main()
