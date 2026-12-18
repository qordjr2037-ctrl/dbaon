package dbaon

import (
	"os"
	"testing"
)

func TestRiskyExample(t *testing.T) {
	b, err := os.ReadFile("examples/risky.sql")
	if err != nil {
		t.Fatal(err)
	}
	got := Lint(string(b))
	if len(got) != 5 {
		t.Fatalf("want 5 findings, got %d: %+v", len(got), got)
	}
}

func TestSafeStatements(t *testing.T) {
	safe := `SET lock_timeout = '3s';
CREATE INDEX CONCURRENTLY idx_a ON t(a);
ALTER TABLE t ADD CONSTRAINT fk FOREIGN KEY (a) REFERENCES u(id) NOT VALID;
ALTER TABLE t VALIDATE CONSTRAINT fk;
ALTER TABLE t ADD COLUMN c timestamptz DEFAULT now();
-- CREATE INDEX idx_b ON t(b);
`
	if got := Lint(safe); len(got) != 0 {
		t.Fatalf("want 0 findings, got %+v", got)
	}
}

func TestCheckWithoutNotValid(t *testing.T) {
	got := Lint("SET lock_timeout='1s'; ALTER TABLE t ADD CONSTRAINT c CHECK (a > 0);")
	if len(got) != 1 || got[0].Risk != rules[5].msg {
		t.Fatalf("got %+v", got)
	}
}
