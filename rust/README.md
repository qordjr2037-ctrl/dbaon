# dbaon

Lints Postgres migration files and flags statements that take heavy locks or rewrite whole tables.

```
cargo install dbaon
dbaon lint-migration migrations/*.sql
```

Exit code 1 when anything is found, so it works as a CI gate. `--format json` prints machine-readable output.

Flags, per statement:

- `CREATE INDEX` without `CONCURRENTLY`
- `ADD COLUMN ... DEFAULT clock_timestamp()/random()/gen_random_uuid()/uuid_generate_v4()` (volatile default, table rewrite)
- `ALTER COLUMN ... TYPE`
- `SET NOT NULL` (add a `CHECK ... NOT VALID`, `VALIDATE` it, then `SET NOT NULL`)
- `FOREIGN KEY` / `CHECK` without `NOT VALID`
- `DROP TABLE/COLUMN`, `RENAME`, `VACUUM FULL`, `CLUSTER`, `LOCK TABLE`
- a file with risky statements and no `SET lock_timeout`

Example:

```
$ dbaon lint-migration examples/risky.sql
== examples/risky.sql
   RISK  CREATE INDEX without CONCURRENTLY locks writes on the table for the whole build
         CREATE INDEX idx_orders_user ON orders(user_id)
   ...
5 finding(s).
```

The Python package in the repository root also runs read-only health checks against a live database (slow queries, unused and duplicate indexes, foreign keys without indexes, bloat).

Hosted weekly report and migration review: https://4eok.185.8.106.224.sslip.io/h/L109?utm_source=crates

MIT license.
