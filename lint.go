// Package dbaon lints Postgres migration SQL for statements that take heavy
// locks or rewrite whole tables. Use it from go test to fail a build before a
// risky migration reaches production.
package dbaon

import (
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
)

// Finding is one risky statement.
type Finding struct {
	Statement string `json:"statement"`
	Risk      string `json:"risk"`
}

type rule struct {
	re       *regexp.Regexp
	unlessRe *regexp.Regexp
	msg      string
}

var notValid = regexp.MustCompile(`\bnot\s+valid\b`)

var rules = []rule{
	{regexp.MustCompile(`\bcreate\s+(unique\s+)?index\b`), regexp.MustCompile(`^\s+concurrently\b`), "CREATE INDEX without CONCURRENTLY locks writes on the table for the whole build"},
	{regexp.MustCompile(`\balter\s+table\b[^;]*\badd\s+column\b[^;]*\bdefault\s+(clock_timestamp\(\)|random\(\)|gen_random_uuid\(\)|uuid_generate_v4\(\))`), nil, "ADD COLUMN with a volatile DEFAULT rewrites the whole table"},
	{regexp.MustCompile(`\balter\s+column\b[^;]*\btype\b`), nil, "ALTER COLUMN TYPE usually rewrites the table under ACCESS EXCLUSIVE lock"},
	{regexp.MustCompile(`\bset\s+not\s+null\b`), nil, "SET NOT NULL scans the table under ACCESS EXCLUSIVE; add a CHECK (...) NOT VALID, VALIDATE it, then SET NOT NULL"},
	{regexp.MustCompile(`\badd\s+(constraint\s+\S+\s+)?foreign\s+key\b`), notValid, "FOREIGN KEY without NOT VALID validates every row while holding locks on both tables"},
	{regexp.MustCompile(`\badd\s+(constraint\s+\S+\s+)?check\b`), notValid, "CHECK constraint without NOT VALID scans the table under lock"},
	{regexp.MustCompile(`\bdrop\s+(table|column)\b`), nil, "DROP is irreversible; make sure no deployed code still reads it"},
	{regexp.MustCompile(`\brename\s+(column|to)\b`), nil, "RENAME breaks running application versions during a rolling deploy"},
	{regexp.MustCompile(`\bvacuum\s+full\b|\bcluster\b`), nil, "VACUUM FULL / CLUSTER rewrites the table under ACCESS EXCLUSIVE lock"},
	{regexp.MustCompile(`\block\s+table\b`), nil, "Explicit LOCK TABLE in a migration"},
}

func (r rule) match(low string) bool {
	loc := r.re.FindStringIndex(low)
	if loc == nil {
		return false
	}
	if r.unlessRe == nil {
		return true
	}
	return !r.unlessRe.MatchString(low[loc[1]:])
}

func stripComments(text string) string {
	lines := strings.Split(text, "\n")
	for i, l := range lines {
		if j := strings.Index(l, "--"); j >= 0 {
			lines[i] = l[:j]
		}
	}
	return strings.Join(lines, "\n")
}

// Lint returns the risky statements in one migration file's SQL.
func Lint(sql string) []Finding {
	clean := stripComments(sql)
	var out []Finding
	for _, stmt := range strings.Split(clean, ";") {
		s := strings.Join(strings.Fields(stmt), " ")
		if s == "" {
			continue
		}
		low := strings.ToLower(s)
		for _, r := range rules {
			if r.match(low) {
				short := []rune(s)
				if len(short) > 160 {
					short = short[:160]
				}
				out = append(out, Finding{Statement: string(short), Risk: r.msg})
			}
		}
	}
	if len(out) > 0 && !strings.Contains(strings.ToLower(clean), "lock_timeout") {
		out = append(out, Finding{Statement: "(file)", Risk: "No SET lock_timeout: a blocked DDL queues every later query behind it"})
	}
	return out
}

// LintGlob lints every file matching pattern (for example "migrations/*.sql")
// and returns findings keyed by file path. Files with no findings are omitted.
func LintGlob(pattern string) (map[string][]Finding, error) {
	files, err := filepath.Glob(pattern)
	if err != nil {
		return nil, err
	}
	sort.Strings(files)
	res := map[string][]Finding{}
	for _, f := range files {
		b, err := os.ReadFile(f)
		if err != nil {
			return nil, err
		}
		if fs := Lint(string(b)); len(fs) > 0 {
			res[f] = fs
		}
	}
	return res, nil
}
