"""SQL/Flux query rendering and parity comparison library.
Extracted from the historical reference implementation; no implicit site discovery.
"""
import datetime as dt
import math
import history_query_support as gate

def stamp(ns):
    return dt.datetime.fromtimestamp(ns / 1e9, dt.timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')

def render_sql(raw, start, stop):
    return (raw.replace('$__timeFrom()', f"'{start}'")
            .replace('$__timeTo()', f"'{stop}'")
            .replace('$__interval_ms', '60000')
            .replace('now()', f"timestamptz '{stop}'"))

def render_flux(flux, start, stop):
    if 'v.timeRangeStart' in flux:
        return (flux.replace('v.timeRangeStart', f'time(v: "{start}")')
                .replace('v.timeRangeStop', f'time(v: "{stop}")').replace('v.windowPeriod', '1m'))
    # Flux imports must precede option declarations.
    lines = flux.splitlines(); i = 0
    while i < len(lines) and lines[i].startswith('import '): i += 1
    lines.insert(i, f'option now = () => time(v: "{stop}")')
    return '\n'.join(lines)

def compare(sql_rows, flux_rows, history, stop_ns, start_ns):
    def unique(rows, time_key, val):
        result = {}
        for r in rows:
            v = val(r)
            if v is None or v == '': continue
            k = gate.ns(r[time_key]); v = float(v)
            if k in result: raise ValueError('duplicate timestamp in query result')
            if not math.isfinite(v): raise ValueError('nonfinite result')
            result[k] = v
        return result
    def value(r):
        columns = [k for k in r if k != 'time']
        if len(columns) != 1: raise ValueError('expected one numeric column')
        return r[columns[0]]
    a = unique(sql_rows, 'time', value); b = unique(flux_rows, '_time', lambda r:r.get('_value'))
    if history:
        # Minute-aligned range: explicit NULL bins are required, not just missing rows.
        expected = list(range(start_ns + 60*10**9, stop_ns + 1, 60*10**9))
        if [gate.ns(r['time']) for r in sql_rows] != expected:
            return False, len(a), len(b), 'bucket_grid'
        if set(a) != set(b): return False, len(a), len(b), 'non_null_bucket_coverage'
        if not a: return False, 0, 0, 'no_samples'
        ok = all(math.isclose(a[k], b[k], rel_tol=1e-8, abs_tol=1e-8) for k in a)
    else:
        if len(a) != 1 or len(b) != 1: return False, len(a), len(b), 'latest_missing_or_ambiguous'
        x,y = next(iter(a)), next(iter(b))
        ok = abs(x-y) <= 1000 and math.isclose(a[x], b[y], rel_tol=1e-8, abs_tol=1e-8)
    return ok, len(a), len(b), 'match' if ok else 'value_or_time_mismatch'

if __name__ == "__main__":
    raise SystemExit("Historical site runner is not distributed; use the documented standalone profile.")
