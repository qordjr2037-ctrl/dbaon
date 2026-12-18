use fancy_regex::Regex;
use std::process::ExitCode;

const LINK: &str = "https://4eok.185.8.106.224.sslip.io/h/L109?utm_source=dbaon-rs";

const RULES: &[(&str, &str)] = &[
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
];

struct Finding {
    statement: String,
    risk: &'static str,
}

fn strip_comments(text: &str) -> String {
    text.lines()
        .map(|l| match l.find("--") {
            Some(i) => &l[..i],
            None => l,
        })
        .collect::<Vec<_>>()
        .join("\n")
}

fn lint_sql(text: &str, rules: &[(Regex, &'static str)]) -> Vec<Finding> {
    let clean = strip_comments(text);
    let mut out = Vec::new();
    for stmt in clean.split(';') {
        let s = stmt.split_whitespace().collect::<Vec<_>>().join(" ");
        if s.is_empty() {
            continue;
        }
        let low = s.to_lowercase();
        for (re, msg) in rules {
            if re.is_match(&low).unwrap_or(false) {
                out.push(Finding { statement: s.chars().take(160).collect(), risk: msg });
            }
        }
    }
    if !out.is_empty() && !clean.to_lowercase().contains("lock_timeout") {
        out.push(Finding {
            statement: "(file)".into(),
            risk: "No SET lock_timeout: a blocked DDL queues every later query behind it",
        });
    }
    out
}

fn json_str(s: &str) -> String {
    let mut o = String::from("\"");
    for c in s.chars() {
        match c {
            '"' => o.push_str("\\\""),
            '\\' => o.push_str("\\\\"),
            '\n' => o.push_str("\\n"),
            '\r' => o.push_str("\\r"),
            '\t' => o.push_str("\\t"),
            c if (c as u32) < 0x20 => o.push_str(&format!("\\u{:04x}", c as u32)),
            c => o.push(c),
        }
    }
    o.push('"');
    o
}

fn usage() -> ExitCode {
    eprintln!("dbaon {}\nusage: dbaon lint-migration [--format text|json] FILE...", env!("CARGO_PKG_VERSION"));
    ExitCode::from(2)
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.is_empty() {
        return usage();
    }
    match args[0].as_str() {
        "--version" | "-V" => {
            println!("dbaon {}", env!("CARGO_PKG_VERSION"));
            return ExitCode::SUCCESS;
        }
        "lint-migration" | "lint" => {}
        _ => return usage(),
    }
    let mut json = false;
    let mut files = Vec::new();
    let mut it = args[1..].iter();
    while let Some(a) = it.next() {
        match a.as_str() {
            "--format" => json = it.next().map(|v| v == "json").unwrap_or(false),
            "--format=json" => json = true,
            "--format=text" => json = false,
            _ => files.push(a.clone()),
        }
    }
    if files.is_empty() {
        return usage();
    }
    let rules: Vec<(Regex, &'static str)> = RULES.iter().map(|(p, m)| (Regex::new(p).expect("rule"), *m)).collect();
    let mut total = 0usize;
    let mut parts = Vec::new();
    for path in &files {
        let text = match std::fs::read_to_string(path) {
            Ok(t) => t,
            Err(e) => {
                eprintln!("{}: {}", path, e);
                return ExitCode::from(2);
            }
        };
        let fs = lint_sql(&text, &rules);
        total += fs.len();
        if json {
            let items: Vec<String> = fs
                .iter()
                .map(|f| format!("{{\"statement\":{},\"risk\":{}}}", json_str(&f.statement), json_str(f.risk)))
                .collect();
            parts.push(format!("{}:[{}]", json_str(path), items.join(",")));
        } else {
            println!("\n== {}", path);
            for f in &fs {
                println!("   RISK  {}\n         {}", f.risk, f.statement);
            }
            if fs.is_empty() {
                println!("   ok, nothing found");
            }
        }
    }
    if json {
        println!("{{{}}}", parts.join(","));
    } else if total > 0 {
        println!("\n{} finding(s). Hosted weekly report + migration review: {}", total, LINK);
    }
    if total > 0 { ExitCode::from(1) } else { ExitCode::SUCCESS }
}
