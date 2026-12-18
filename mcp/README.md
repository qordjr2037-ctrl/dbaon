# dbaon-mcp

MCP server that lets your coding agent check a Postgres migration before it runs. It flags statements that take `ACCESS EXCLUSIVE` locks or rewrite a table:

- `CREATE INDEX` without `CONCURRENTLY`
- `ADD COLUMN ... DEFAULT gen_random_uuid()` and other volatile defaults
- `ALTER COLUMN ... TYPE`
- `SET NOT NULL` without a validated `CHECK` first
- `FOREIGN KEY` / `CHECK` without `NOT VALID`
- `DROP TABLE/COLUMN`, `RENAME`, `VACUUM FULL`, `CLUSTER`, `LOCK TABLE`
- risky DDL with no `SET lock_timeout`

No database connection, no dependencies. Works with Supabase, Prisma, Drizzle, Rails, Django, goose, Flyway or plain `.sql` files.

## Tools

| tool | input |
|---|---|
| `lint_migration_sql` | `sql`: migration text |
| `lint_migration_files` | `paths`: files or globs, e.g. `supabase/migrations/*.sql` |

## Install

Claude Code:

```
claude mcp add dbaon -- npx -y dbaon-mcp
```

Cursor / Claude Desktop / Cline (`mcpServers`):

```json
{
  "mcpServers": {
    "dbaon": { "command": "npx", "args": ["-y", "dbaon-mcp"] }
  }
}
```

Then ask: "check supabase/migrations for statements that lock tables".

## CLI

```
npx dbaon-mcp lint supabase/migrations/*.sql
```

Exit code 1 when anything is found. Same rules as the [dbaon](https://github.com/qordjr2037-ctrl/dbaon) Python, Go and Rust CLIs and GitHub Action.

## Hosted

Weekly report on your database and a reviewed migration plan before each deploy: https://4eok.185.8.106.224.sslip.io/h/L109?utm_source=dbaon-mcp

MIT license.
