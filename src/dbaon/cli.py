import argparse
import json
import os
import re
import sys

from . import __version__

LINK = "https://4eok.185.8.106.224.sslip.io/h/L109?utm_source=dbaon-cli"

CHECKS = {}


def check(name, title):
    def deco(fn):
        CHECKS[name] = (title, fn)
        return fn
    return deco


def q(cur, sql, args=None):
    cur.execute(sql, args or ())
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


@check("slow", "Top queries by total execution time (pg_stat_statements)")
def slow(cur, limit):
    cur.execute("select 1 from pg_extension where extname='pg_stat_statements'")
    if not cur.fetchone():
        return [{"note": "pg_stat_statements not installed: CREATE EXTENSION pg_stat_statements; and add it to shared_preload_libraries"}]
    rows = q(cur, """select calls, round(total_exec_time::numeric,1) as total_ms,
        round(mean_exec_time::numeric,2) as mean_ms, rows,
        round(100.0*shared_blks_hit/nullif(shared_blks_hit+shared_blks_read,0),1) as hit_pct,
        left(regexp_replace(query,'\s+',' ','g'),160) as query
        from pg_stat_statements where dbid=(select oid from pg_database where datname=current_database())
        order by total_exec_time desc limit %s""", (limit,))
    return rows


@check("unused-indexes", "Indexes never scanned since stats reset (excluding unique/PK)")
def unused(cur, limit):
    return q(cur, """select s.schemaname, s.relname as table, s.indexrelname as index,
        pg_size_pretty(pg_relation_size(s.indexrelid)) as size, s.idx_scan
        from pg_stat_user_indexes s join pg_index i on i.indexrelid=s.indexrelid
        where s.idx_scan=0 and not i.indisunique and not i.indisprimary
        order by pg_relation_size(s.indexrelid) desc limit %s""", (limit,))


@check("duplicate-indexes", "Indexes whose columns are a prefix of another index on the same table")
def dup(cur, limit):
    return q(cur, """with ix as (select indrelid, indexrelid, indkey::text as k, indisunique,
        pg_get_expr(indpred,indrelid) as pred from pg_index)
        select a.indrelid::regclass as table, a.indexrelid::regclass as redundant,
        b.indexrelid::regclass as covered_by,
        pg_size_pretty(pg_relation_size(a.indexrelid)) as size
        from ix a join ix b on a.indrelid=b.indrelid and a.indexrelid<>b.indexrelid
        and (b.k=a.k or b.k like a.k||' %%') and not a.indisunique
        and coalesce(a.pred,'')=coalesce(b.pred,'')
        join pg_class c on c.oid=a.indrelid join pg_namespace n on n.oid=c.relnamespace
        where n.nspname not in ('pg_catalog','information_schema')
        order by pg_relation_size(a.indexrelid) desc limit %s""", (limit,))


@check("fk-no-index", "Foreign keys without a supporting index (slow deletes/joins)")
def fk(cur, limit):
    return q(cur, """select c.conrelid::regclass as table, c.conname as fk,
        array_to_string(array(select attname from pg_attribute where attrelid=c.conrelid and attnum=any(c.conkey)),',') as columns
        from pg_constraint c where c.contype='f' and not exists (
          select 1 from pg_index i where i.indrelid=c.conrelid
          and (i.indkey::int2[])[0:array_length(c.conkey,1)-1] @> c.conkey
          and (i.indkey::int2[])[0:array_length(c.conkey,1)-1] <@ c.conkey)
        order by 1 limit %s""", (limit,))


@check("seq-scans", "Large tables read mostly by sequential scans")
def seq(cur, limit):
    return q(cur, """select schemaname, relname as table, seq_scan, coalesce(idx_scan,0) as idx_scan,
        n_live_tup as rows, pg_size_pretty(pg_relation_size(relid)) as size
        from pg_stat_user_tables where seq_scan > coalesce(idx_scan,0) and n_live_tup > 10000
        order by seq_tup_read desc limit %s""", (limit,))


@check("bloat", "Dead tuples and vacuum age")
def bloat(cur, limit):
    return q(cur, """select schemaname, relname as table, n_live_tup, n_dead_tup,
        round(100.0*n_dead_tup/nullif(n_live_tup+n_dead_tup,0),1) as dead_pct,
        greatest(last_vacuum,last_autovacuum) as last_vacuum
        from pg_stat_user_tables where n_dead_tup > 1000
        order by n_dead_tup desc limit %s""", (limit,))


@check("health", "Cache hit ratio, connections, long transactions")
def health(cur, limit):
    r = q(cur, """select round(100.0*sum(blks_hit)/nullif(sum(blks_hit)+sum(blks_read),0),2) as cache_hit_pct,
        (select count(*) from pg_stat_activity) as connections,
        (select setting::int from pg_settings where name='max_connections') as max_connections,
        (select count(*) from pg_stat_activity where state='idle in transaction') as idle_in_tx,
        (select coalesce(max(extract(epoch from now()-xact_start))::int,0) from pg_stat_activity where xact_start is not null and pid<>pg_backend_pid()) as longest_tx_s
        from pg_stat_database""")
    return r


RULES = [
    (r"\bcreate\s+(unique\s+)?index\b(?!\s+concurrently)", "CREATE INDEX without CONCURRENTLY locks writes on the table for the whole build"),
    (r"\balter\s+table\b[^;]*\badd\s+column\b[^;]*\bdefault\s+(clock_timestamp\(\)|random\(\)|gen_random_uuid\(\)|uuid_generate_v4\(\))", "ADD COLUMN with a volatile DEFAULT rewrites the whole table"),
    (r"\balter\s+column\b[^;]*\btype\b", "ALTER COLUMN TYPE usually rewrites the table under ACCESS EXCLUSIVE lock"),
    (r"\bset\s+not\s+null\b", "SET NOT NULL scans the table under ACCESS EXCLUSIVE; add a CHECK (...) NOT VALID, VALIDATE it, then SET NOT NULL"),
    (r"\badd\s+(constraint\s+\S+\s+)?foreign\s+key\b(?![^;]*\bnot\s+valid\b)", "FOREIGN KEY without NOT VALID validates every row while holding locks on both tables"),
    (r"\badd\s+(constraint\s+\S+\s+)?check\b(?![^;]*\bnot\s+valid\b)", "CHECK constraint without NOT VALID scans the table under lock"),
    (r"\bdrop\s+(table|column)\b", "DROP is irreversible; make sure no deployed code still reads it"),
    (r"\brename\s+(column|to)\b", "RENAME breaks running application versions during a rolling deploy"),
    (r"\bvacuum\s+full\b|\bcluster\b", "VACUUM FULL / CLUSTER rewrites the table under ACCESS EXCLUSIVE lock"),
    (r"\block\s+table\b", "Explicit LOCK TABLE in a migration"),
]


def lint_sql(text):
    findings = []
    clean = re.sub(r"--[^\n]*", "", text)
    for stmt in clean.split(";"):
        s = " ".join(stmt.split())
        if not s:
            continue
        low = s.lower()
        for pat, msg in RULES:
            if re.search(pat, low):
                findings.append({"statement": s[:160], "risk": msg})
    if findings and "lock_timeout" not in clean.lower():
        findings.append({"statement": "(file)", "risk": "No SET lock_timeout: a blocked DDL queues every later query behind it"})
    return findings


def show(title, rows, fmt):
    if fmt == "json":
        return
    print("\n== " + title)
    if not rows:
        print("   ok, nothing found")
        return
    for r in rows:
        print("   " + "  ".join(f"{k}={v}" for k, v in r.items()))


def footer(n):
    if n:
        print(f"\n{n} finding(s). Hosted weekly report + migration review: {LINK}")


def cmd_check(a):
    try:
        import psycopg
    except ImportError:
        sys.exit("psycopg is required: pip install 'dbaon[pg]'")
    dsn = a.dsn or os.environ.get("DATABASE_URL") or ""
    out, total = {}, 0
    with psycopg.connect(dsn, autocommit=True) as con:
        with con.cursor() as cur:
            names = a.only.split(",") if a.only else list(CHECKS)
            for n in names:
                title, fn = CHECKS[n]
                try:
                    rows = fn(cur, a.limit)
                except Exception as e:
                    rows = [{"error": str(e).splitlines()[0]}]
                out[n] = rows
                if n not in ("health", "slow"):
                    total += len(rows)
                show(title, rows, a.format)
    if a.format == "json":
        print(json.dumps(out, default=str, indent=2))
    else:
        footer(total)
    return 1 if (a.fail_on_findings and total) else 0


def cmd_lint(a):
    total = 0
    res = {}
    for path in a.files:
        with open(path, encoding="utf-8") as f:
            fs = lint_sql(f.read())
        res[path] = fs
        total += len(fs)
        if a.format != "json":
            print(f"\n== {path}")
            for x in fs:
                print(f"   RISK  {x['risk']}\n         {x['statement']}")
            if not fs:
                print("   ok")
    if a.format == "json":
        print(json.dumps(res, indent=2))
    else:
        footer(total)
    return 1 if total else 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="dbaon", description="Postgres slow query, index and migration risk checks")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="inspect a live database")
    c.add_argument("dsn", nargs="?", help="postgres://... (default: $DATABASE_URL)")
    c.add_argument("--only", help="comma list: " + ",".join(CHECKS))
    c.add_argument("--limit", type=int, default=10)
    c.add_argument("--format", choices=["text", "json"], default="text")
    c.add_argument("--fail-on-findings", action="store_true")
    c.set_defaults(fn=cmd_check)
    l = sub.add_parser("lint-migration", help="flag locking/rewriting statements in .sql migrations")
    l.add_argument("files", nargs="+")
    l.add_argument("--format", choices=["text", "json"], default="text")
    l.set_defaults(fn=cmd_lint)
    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
