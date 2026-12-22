"""Sandbox entrypoint for predicted-crypto-race-02.

The grader runs this offline twice and compares the output bytes, so the
whole job is one deterministic copy: PREDICTED.json sitting next to this
file (mounted at /bot in the sandbox) is reproduced verbatim as
/output/PREDICTED.json. No network, no secrets, standard library only.
"""

import os
import shutil
import sys


def locate_source():
    """Find PREDICTED.json beside this script, wherever it was mounted."""
    here = os.path.dirname(os.path.abspath(__file__))
    for candidate in (os.path.join(here, "PREDICTED.json"), "/bot/PREDICTED.json"):
        if os.path.isfile(candidate):
            return candidate
    raise FileNotFoundError("PREDICTED.json not found next to main.py or in /bot")


def main():
    source = locate_source()
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    target = os.path.join(out_dir, "PREDICTED.json")
    with open(source, "rb") as fh:
        payload = fh.read()
    # Write via a temp name then rename so a killed run never leaves a
    # truncated file behind for the byte comparison.
    tmp = target + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(payload)
    os.replace(tmp, target)
    print(f"copied {len(payload)} bytes to {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
