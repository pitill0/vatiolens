"""Archive SQL generation and bounded diagnostic helpers.
Extracted from the historical reference implementation; no implicit site discovery.
"""
import re
import time
from backup_validation_support import b, TABLES
from backup import need
import oss_rollups as oss

def sql_diagnostic(raw):
    """Only fixed categories and SQLSTATE, never raw SQL, row data or secrets."""
    errors=re.findall(rb'(?:ERROR|FATAL):\s+([^\r\n]+)',raw)
    last=errors[-1] if errors else b''
    match=re.match(rb'([0-9A-Z]{5}):\s+',last)
    state=match.group(1).decode() if match else 'unknown'
    low=last.lower()
    categories=((b'permission denied','permission-denied'),(b'must be owner','ownership'),
                (b'lock timeout','lock-timeout'),(b'statement timeout','statement-timeout'),
                (b'cannot lock','lock-unsupported'),(b'not supported','unsupported'),(b'variable not found in subplan target list','planner-target-list'),
                (b'child rel','planner-child-relation'),(b'whole-row','whole-row-reference'),(b'whole row','whole-row-reference'),
                (b'could not find pathkey','planner-pathkey'),(b'could not find attribute','planner-attribute'),
                (b'compressed','compression'),(b'columnstore','compression'),
                (b'duplicate key','duplicate-key'),(b'archive ','archive-validation'))
    category=next((v for k,v in categories if k in low),'unclassified')
    stages=re.findall(rb'^VATIOLENS_ARCHIVE_PHASE=(lock|stage|copy|snapshot|validate|merge|resnapshot|parity|commit)\s*$',raw,re.M)
    return state,category,stages[-1].decode() if stages else 'unknown'

def sql_location(raw):
    # PostgreSQL verbose C-source location only; no SQL, DETAIL or row data.
    matches=re.findall(rb'^LOCATION:\s+([A-Za-z_][A-Za-z0-9_]{0,95}),\s+([A-Za-z0-9_]{1,80}\.c):([0-9]{1,7})\s*$',raw,re.M)
    return ':'.join(x.decode() for x in matches[-1]) if matches else 'unknown'

def archive_sql(table,columns,day,rows,verify_only=False):
    """Materialize typed day rows before comparing; no compressed-table joins."""
    need(table in TABLES and columns and len(set(columns))==len(columns) and all(re.fullmatch(r'[a-z_][a-z0-9_]*',c) for c in columns),'invalid archive columns')
    need({'observed_at','source_id','message_id'}<=set(columns) and isinstance(rows,int) and rows>=0,'invalid archive contract')
    cols=','.join(columns);pred=oss.predicate(day)
    # The disposable target is guarded by restore_day. Ordinary ingestion
    # takes a parent write lock; verification uses an MVCC snapshot only.
    lock='' if verify_only else f"\\warn VATIOLENS_ARCHIVE_PHASE=lock\nLOCK TABLE ONLY telemetry.{table} IN SHARE ROW EXCLUSIVE MODE;\n"
    prefix=f"""\\set VERBOSITY verbose
BEGIN ISOLATION LEVEL REPEATABLE READ; SET LOCAL statement_timeout='120s'; SET LOCAL lock_timeout='3s'; SET LOCAL max_parallel_workers_per_gather=0;
{lock}\\warn VATIOLENS_ARCHIVE_PHASE=stage
CREATE TEMP TABLE archive_stage ON COMMIT DROP AS SELECT {cols} FROM telemetry.{table} WITH NO DATA;
ALTER TABLE archive_stage ADD PRIMARY KEY (observed_at,source_id,message_id);
\\warn VATIOLENS_ARCHIVE_PHASE=copy
COPY archive_stage ({cols}) FROM STDIN WITH (FORMAT CSV, HEADER true);
"""
    # The only source access is a simple explicit-column scan over the day.
    # A physical temp table is a planner barrier (not an inline subquery).
    # All comparisons and missing-key discovery use ordinary rowstore tables.
    select=f'SELECT {cols} FROM telemetry.{table} WHERE {pred}'
    diff=' OR '.join(f's.{c} IS DISTINCT FROM t.{c}' for c in columns)
    match='observed_at,source_id,message_id'
    suffix=f"""\\.
\\warn VATIOLENS_ARCHIVE_PHASE=snapshot
CREATE TEMP TABLE archive_current ON COMMIT DROP AS {select};
ALTER TABLE archive_current ADD PRIMARY KEY ({match});
\\warn VATIOLENS_ARCHIVE_PHASE=validate
DO $$ BEGIN
 IF (SELECT count(*) FROM archive_stage) <> {rows} OR EXISTS (SELECT FROM archive_stage WHERE NOT ({pred})) THEN RAISE EXCEPTION 'archive bounds/count mismatch'; END IF;
 IF EXISTS (SELECT FROM archive_stage s JOIN archive_current t USING({match}) WHERE {diff}) THEN RAISE EXCEPTION 'archive key collision'; END IF;
END $$;
"""
    if not verify_only:
        selected=','.join('s.'+c for c in columns)
        missing=f'SELECT {selected} FROM archive_stage s LEFT JOIN archive_current t USING({match}) WHERE t.observed_at IS NULL'
        suffix+=f"""\\warn VATIOLENS_ARCHIVE_PHASE=merge
DO $$ BEGIN
 IF EXISTS (SELECT FROM archive_stage s LEFT JOIN archive_current t USING({match}) WHERE t.observed_at IS NULL) THEN
 INSERT INTO telemetry.{table} ({cols}) {missing}
 ON CONFLICT ({match}) DO NOTHING;
 END IF;
END $$;
\\warn VATIOLENS_ARCHIVE_PHASE=resnapshot
TRUNCATE archive_current;
INSERT INTO archive_current ({cols}) {select};
"""
    else:
        suffix+=f"""DO $$ BEGIN IF (SELECT count(*) FROM archive_current) <> {rows} THEN RAISE EXCEPTION 'archive complete day mismatch'; END IF; END $$;
"""
    suffix+=f"""\\warn VATIOLENS_ARCHIVE_PHASE=parity
DO $$ BEGIN IF EXISTS (SELECT FROM archive_stage s LEFT JOIN archive_current t USING({match}) WHERE t.observed_at IS NULL OR {diff}) THEN RAISE EXCEPTION 'archive restore mismatch'; END IF; END $$;
\\warn VATIOLENS_ARCHIVE_PHASE=commit
{'ROLLBACK' if verify_only else 'COMMIT'};
"""
    return prefix,suffix

def job_stats(db,job):
    result=db.sql(f"SELECT coalesce(total_successes,0)::text || ':' || coalesce(total_failures,0)::text FROM timescaledb_information.job_stats WHERE job_id={job};")
    return tuple(map(int,result.split(':'))) if result else (0,0)

def run_scheduler(db,jobs):
    for job in jobs:
        success,fail=job_stats(db,job)
        db.sql(f"SELECT public.alter_job({job}, next_start=>now()+INTERVAL '2 seconds');")
        end=time.monotonic()+90
        while time.monotonic()<end:
            now_success,now_fail=job_stats(db,job)
            need(now_fail==fail,'scheduled job failed '+str(job))
            if now_success>success:break
            time.sleep(2)
        else:raise RuntimeError('scheduler timeout job='+str(job))
        print(f'SCHEDULER_JOB=PASS id={job} successes={now_success}',flush=True)
