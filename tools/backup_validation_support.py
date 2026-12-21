"""Backup fingerprint comparison helpers.
Extracted from the historical reference implementation; no implicit site discovery.
"""
import datetime as dt
import sys
from pathlib import Path
LIFECYCLE = Path(__file__).resolve().parents[1] / "deploy/timescaledb/lifecycle"
sys.path.insert(0,str(LIFECYCLE))
import backup as b
TABLES = b.TABLES

def same_raw(actual, expected):
    return all(actual[k]==expected[k] and b.totals(actual)[k]>0 for k in TABLES)

def bounds(groups):
    days=[dt.date.fromisoformat(x['day'][:10]) for k in TABLES for x in groups[k]]
    b.need(days,'empty history')
    return (min(days)-dt.timedelta(days=2)).isoformat(), (max(days)+dt.timedelta(days=3)).isoformat()
