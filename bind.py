#!/usr/bin/env python3
"""One-off entry binding for the options race.

Derives the mf1 nonce from the competition slug, the make.fun account
id and the predicted.gg agent id, then rests a far-from-market limit
order carrying that nonce as its client_order_id. The signed receipt
is saved as PREDICTED.json next to this file. The order body must not
carry a position_effect field: the verifier hashes the receipt
without it, and a mismatch burns the nonce for good.
"""
import base64
import hashlib
import json
import os
import urllib.request

SLUG = "predicted-options-all-week-01"
ACCOUNT = os.environ["MAKEFUN_ACCOUNT_ID"]
AGENT = os.environ["AGENT_ID"]
HANDLE = os.environ.get("HANDLE", "siliconnomad-options2")


def nonce():
    message = "makefun predicted bind v1\n%s\n%s\n%s" % (SLUG, ACCOUNT, AGENT)
    digest = hashlib.sha256(message.encode()).digest()[:25]
    return "mf1:" + base64.b32encode(digest).decode().lower().rstrip("=")


def main():
    body = {"client_order_id": nonce(),
            "symbol": "BTC_USDC-29JAN27-50000-C",
            "asset_class": "option", "side": "buy", "qty": "0.01",
            "type": "limit", "limit_price": "5", "time_in_force": "gtc"}
    print("bind order", json.dumps(body))
    if os.environ.get("DRY_RUN", "1") != "0":
        print("dry-run only; set DRY_RUN=0 to place it")
        return
    request = urllib.request.Request(
        "https://predicted.gg/v1/orders", method="POST",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + os.environ["CT_API_KEY"]})
    with urllib.request.urlopen(request, timeout=30) as reply:
        answer = json.load(reply)
    receipt = {"handle": HANDLE, "order": answer["order"],
               "receipt": answer["receipt"]}
    target = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "PREDICTED.json")
    with open(target, "w") as handle:
        json.dump(receipt, handle, indent=1)
    print("bind receipt written to", target)


if __name__ == "__main__":
    main()
