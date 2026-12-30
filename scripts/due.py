"""Decide what a scheduled run should make: prints "long", "short" or "none".

GitHub starts scheduled workflows late (often hours) and sometimes drops them, so the workflow checks every
2 hours and this script decides from data/history.json whether a slot in config.yaml is still owed:
  - a slot counts as owed once its time has passed (today or yesterday) and nothing of that kind was made since it;
  - a late run makes the most recent owed slot only (no burst of catch-up uploads);
  - long videos win if both are owed (the Short follows on the next check).
"""
import datetime as dt
import json
import os
import sys

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHORT_KINDS = ("short_story", "short_fact")


def since(history, kinds, t):
    out = []
    for h in history:
        try:
            if h.get("kind") in kinds and dt.datetime.fromisoformat(h["ts"].replace("Z", "+00:00")) >= t:
                out.append(h)
        except (KeyError, ValueError):
            pass
    return out


def owed(now, history, hms, kinds, days=None, grace_h=10):
    slots = [dt.datetime.combine(now.date() - dt.timedelta(days=d), dt.time(h, m), dt.timezone.utc)
             for d in (0, 1) for h, m in hms]
    slots = [s for s in slots if s <= now and (days is None or s.weekday() in days)]
    if not slots:
        return False
    slot = max(slots)
    if now - slot > dt.timedelta(hours=grace_h):  # too late: skip this slot rather than post at 4 a.m.
        return False
    return not since(history, kinds, slot)


def main():
    cfg = yaml.safe_load(open(os.path.join(ROOT, "config.yaml")))
    try:
        history = json.load(open(os.path.join(ROOT, "data", "history.json")))
    except FileNotFoundError:
        history = []
    now = dt.datetime.now(dt.timezone.utc)
    if len(sys.argv) > 1:  # for testing: due.py 2026-12-30T13:00
        now = dt.datetime.fromisoformat(sys.argv[1]).replace(tzinfo=dt.timezone.utc)
    sc = cfg["schedule"]
    if owed(now, history, [sc["long_slot_utc"]], ("long",), set(sc["long_days"]), grace_h=6):
        print("long")
    elif owed(now, history, sc["short_slots_utc"], SHORT_KINDS):
        print("short")
    else:
        print("none")


if __name__ == "__main__":
    main()
