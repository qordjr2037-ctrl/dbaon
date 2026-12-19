# dbaon

Postgres checks you can run in one command: slow queries, unused and duplicate indexes, foreign keys without indexes, sequential-scan hot spots, dead tuples, cache hit ratio. Plus a linter that flags migration statements that lock or rewrite tables.

**[Try Online in Browser (Zero Install)](https://qordjr2037-ctrl.github.io/dbaon/)** — paste any PostgreSQL migration SQL or `EXPLAIN` plan for instant client-side lock &amp; slow-query analysis with shareable `#r=` links.

```
pipx install "git+https://github.com/qordjr2037-ctrl/dbaon#egg=dbaon[pg]"
dbaon check postgres://user:pass@host:5432/app
dbaon lint-migration migrations/*.sql
```

## MCP server for coding agents

Let Claude Code, Cursor or Cline check a migration before applying it ([dbaon-mcp](mcp/), listed in the official MCP Registry as `io.github.qordjr2037-ctrl/dbaon` and on [Glama](https://glama.ai/mcp/servers/@qordjr2037-ctrl/dbaon)):

```
claude mcp add dbaon -- npx -y dbaon-mcp
```

### Glama MCP server listing

[![dbaon MCP server](https://glama.ai/mcp/servers/@qordjr2037-ctrl/dbaon/badges/card.svg)](https://glama.ai/mcp/servers/@qordjr2037-ctrl/dbaon)

On the [dbaon Glama listing](https://glama.ai/mcp/servers/@qordjr2037-ctrl/dbaon) you can:

- browse the server's tools (`lint_migration`) and check its quality score
- test the server online before installing using [MCP Inspector](https://glama.ai/mcp/inspector)

## GitHub Action

```yaml
- uses: actions/checkout@v4
- uses: qordjr2037-ctrl/dbaon@v1
  with:
    files: "db/migrations/**/*.sql"
```

Fails the job when a migration would lock or rewrite a table, and writes the findings to the job summary.

## pre-commit

```yaml
- repo: https://github.com/qordjr2037-ctrl/dbaon
  rev: v1
  hooks:
    - id: dbaon-lint-migration
```

## Go: fail `go test` on a risky migration

Works with goose, golang-migrate, atlas, sqlc or plain `.sql` files. No database needed.

```
go get github.com/qordjr2037-ctrl/dbaon
```

```go
package migrations_test

import (
	"testing"

	"github.com/qordjr2037-ctrl/dbaon"
)

func TestMigrationsDoNotLockTables(t *testing.T) {
	found, err := dbaon.LintGlob("migrations/*.sql")
	if err != nil {
		t.Fatal(err)
	}
	for file, fs := range found {
		for _, f := range fs {
			t.Errorf("%s: %s\n  %s", file, f.Risk, f.Statement)
		}
	}
}
```

CLI without Python: `go install github.com/qordjr2037-ctrl/dbaon/cmd/dbaon@latest` then `dbaon lint-migration migrations/*.sql`.

## check

| check | finds |
|---|---|
| slow | top statements by total time from pg_stat_statements, with mean time and buffer hit % |
| unused-indexes | non-unique indexes with idx_scan = 0, largest first |
| duplicate-indexes | an index whose column list is a prefix of another index |
| fk-no-index | foreign keys with no index starting with the FK columns |
| seq-scans | tables over 10k rows read more by seq scan than by index |
| bloat | dead tuples and last vacuum time |
| health | cache hit %, connections vs max_connections, idle in transaction, longest transaction |

`--format json` for CI, `--fail-on-findings` to exit 1. Read-only: it only runs SELECTs on pg_catalog and pg_stat views.

## lint-migration

Flags, per statement:

- `CREATE INDEX` without `CONCURRENTLY`
- `ADD COLUMN ... DEFAULT clock_timestamp()/random()/gen_random_uuid()` (volatile default, table rewrite)
- `ALTER COLUMN ... TYPE`
- `SET NOT NULL` (use a `CHECK ... NOT VALID` + `VALIDATE` first)
- `FOREIGN KEY` / `CHECK` without `NOT VALID`
- `DROP TABLE/COLUMN`, `RENAME`, `VACUUM FULL`, `CLUSTER`, `LOCK TABLE`
- a file with risky DDL and no `SET lock_timeout`

Exit code 1 when anything is found, so it can gate a pull request.

```yaml
- run: pipx run --spec git+https://github.com/qordjr2037-ctrl/dbaon dbaon lint-migration db/migrations/*.sql
```

## Hosted

Weekly report on your database and a reviewed migration plan before each deploy: https://4eok.185.8.106.224.sslip.io/h/L109?utm_source=github

MIT license.
