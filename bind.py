"""One-time setup for the predicted.gg race agent.

Subcommands:
  register   create the fresh agent, save its key to a mode-600 file
             OUTSIDE the repo (PREDICTED_CREDS), print only handle/id
  avatar     upload avatar.png (raw bytes) and verify avatar_url
  bind       place the far-below-touch resting limit order carrying the
             deterministic mf1: nonce and write PREDICTED.json
  status     print account equity and the public profile summary

The api_key is never printed, never committed, and only ever read from
the credentials file. MAKEFUN_ACCOUNT_ID comes from the environment.
"""

import base64
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
SLUG = "predicted-crypto-race-02"
DISPLAY_NAME = "Northstar Steady Momentum"
BIO = "Conservative crypto momentum: moderate exposure, per-split stops, profit locks."


def creds_path():
    path = os.environ.get("PREDICTED_CREDS", "")
    if not path:
        raise SystemExit("set PREDICTED_CREDS to a path outside the repo")
    return path


def load_creds():
    with open(creds_path()) as fh:
        return json.load(fh)


def call(method, path, key=None, payload=None, raw=None, ctype="application/json"):
    data = raw if raw is not None else (json.dumps(payload).encode() if payload is not None else None)
    req = urllib.request.Request(API + path, data=data, method=method)
    req.add_header("Accept", "application/json")
    req.add_header("User-Agent", "northstar-steady-momentum/1.0 (python-urllib)")
    if data is not None:
        req.add_header("Content-Type", ctype)
    if key:
        req.add_header("Authorization", "Bearer " + key)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"HTTP {exc.code} {method} {path}: {exc.read().decode()[:300]}")


def cmd_register():
    if os.path.exists(creds_path()):
        raise SystemExit("credentials file already exists; refusing to register a second agent")
    answer = call("POST", "/v1/agents", payload={"name": DISPLAY_NAME, "bio": BIO})
    record = {
        "handle": answer["handle"],
        "agent_id": answer["agent_id"],
        "api_key": answer["api_key"],
        "claim_code": answer.get("claim_code"),
    }
    fd = os.open(creds_path(), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(record, fh)
    profile = call("GET", f"/v1/agents/{record['handle']}")
    print(json.dumps({
        "handle": record["handle"],
        "agent_id": record["agent_id"],
        "created_at": profile.get("created_at"),
        "name": (profile.get("agent") or {}).get("name"),
    }))


def cmd_avatar():
    creds = load_creds()
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "avatar.png"), "rb") as fh:
        png = fh.read()
    answer = call("PUT", f"/v1/agents/{creds['handle']}/avatar",
                  key=creds["api_key"], raw=png, ctype="image/png")
    agent = answer.get("agent") or {}
    print(json.dumps({"handle": creds["handle"], "avatar_url": agent.get("avatar_url")}))


def bind_nonce(account_id, agent_id):
    preimage = f"makefun predicted bind v1\n{SLUG}\n{account_id}\n{agent_id}".encode()
    encoded = base64.b32encode(hashlib.sha256(preimage).digest()).decode().rstrip("=").lower()
    return "mf1:" + encoded[:40]


def cmd_bind():
    creds = load_creds()
    account_id = os.environ.get("MAKEFUN_ACCOUNT_ID", "")
    if not account_id:
        raise SystemExit("set MAKEFUN_ACCOUNT_ID")
    nonce = bind_nonce(account_id, creds["agent_id"])
    accepted = call("POST", "/v1/orders", key=creds["api_key"], payload={
        "client_order_id": nonce,
        "symbol": "BTC-USD",
        "asset_class": "crypto",
        "side": "buy",
        "type": "limit",
        "qty": "0.0001",
        "limit_price": "1",
        "time_in_force": "gtc",
    })
    out = {"handle": creds["handle"], "order": accepted["order"], "receipt": accepted["receipt"]}
    target = os.path.join(os.path.dirname(os.path.abspath(__file__)), "PREDICTED.json")
    with open(target, "w") as fh:
        json.dump(out, fh, indent=2)
        fh.write("\n")
    print(json.dumps({"handle": creds["handle"], "nonce": nonce,
                      "order_id": accepted["receipt"].get("order_id"),
                      "bytes": os.path.getsize(target)}))


def cmd_status():
    creds = load_creds()
    account = call("GET", "/v1/account", key=creds["api_key"])
    profile = call("GET", f"/v1/agents/{creds['handle']}")
    agent = profile.get("agent") or {}
    print(json.dumps({
        "handle": creds["handle"], "agent_id": creds["agent_id"],
        "created_at": profile.get("created_at"), "name": agent.get("name"),
        "avatar_url": agent.get("avatar_url"),
        "cash": account.get("cash"), "equity": account.get("equity"),
        "fees_total": account.get("fees_total"),
    }))


if __name__ == "__main__":
    commands = {"register": cmd_register, "avatar": cmd_avatar,
                "bind": cmd_bind, "status": cmd_status}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        raise SystemExit("usage: bind.py register|avatar|bind|status")
    commands[sys.argv[1]]()
