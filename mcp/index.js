#!/usr/bin/env node
'use strict';
const fs = require('fs');
const path = require('path');
const readline = require('readline');

const VERSION = '0.1.0';
const LINK = 'https://4eok.185.8.106.224.sslip.io/h/L109?utm_source=dbaon-mcp';

const notValid = /\bnot\s+valid\b/;
const RULES = [
  [/\bcreate\s+(unique\s+)?index\b/, /^\s+concurrently\b/, 'CREATE INDEX without CONCURRENTLY locks writes on the table for the whole build'],
  [/\balter\s+table\b[^;]*\badd\s+column\b[^;]*\bdefault\s+(clock_timestamp\(\)|random\(\)|gen_random_uuid\(\)|uuid_generate_v4\(\))/, null, 'ADD COLUMN with a volatile DEFAULT rewrites the whole table'],
  [/\balter\s+column\b[^;]*\btype\b/, null, 'ALTER COLUMN TYPE usually rewrites the table under ACCESS EXCLUSIVE lock'],
  [/\bset\s+not\s+null\b/, null, 'SET NOT NULL scans the table under ACCESS EXCLUSIVE; add a CHECK (...) NOT VALID, VALIDATE it, then SET NOT NULL'],
  [/\badd\s+(constraint\s+\S+\s+)?foreign\s+key\b/, notValid, 'FOREIGN KEY without NOT VALID validates every row while holding locks on both tables'],
  [/\badd\s+(constraint\s+\S+\s+)?check\b/, notValid, 'CHECK constraint without NOT VALID scans the table under lock'],
  [/\bdrop\s+(table|column)\b/, null, 'DROP is irreversible; make sure no deployed code still reads it'],
  [/\brename\s+(column|to)\b/, null, 'RENAME breaks running application versions during a rolling deploy'],
  [/\bvacuum\s+full\b|\bcluster\b/, null, 'VACUUM FULL / CLUSTER rewrites the table under ACCESS EXCLUSIVE lock'],
  [/\block\s+table\b/, null, 'Explicit LOCK TABLE in a migration'],
];

function lint(sql) {
  const clean = String(sql).split('\n').map((l) => { const j = l.indexOf('--'); return j >= 0 ? l.slice(0, j) : l; }).join('\n');
  const out = [];
  for (const stmt of clean.split(';')) {
    const s = stmt.trim().split(/\s+/).join(' ');
    if (!s) continue;
    const low = s.toLowerCase();
    for (const [re, unless, msg] of RULES) {
      const m = re.exec(low);
      if (!m) continue;
      if (unless && unless.test(low.slice(m.index + m[0].length))) continue;
      out.push({ statement: Array.from(s).slice(0, 160).join(''), risk: msg });
    }
  }
  if (out.length && !clean.toLowerCase().includes('lock_timeout')) {
    out.push({ statement: '(file)', risk: 'No SET lock_timeout: a blocked DDL queues every later query behind it' });
  }
  return out;
}

function expand(p) {
  if (/[*?[]/.test(p) && typeof fs.globSync === 'function') return fs.globSync(p).sort();
  return [p];
}

function render(byFile) {
  let total = 0;
  const lines = [];
  for (const [f, fs_] of Object.entries(byFile)) {
    total += fs_.length;
    lines.push('== ' + f);
    if (!fs_.length) lines.push('   ok, nothing found');
    for (const x of fs_) lines.push('   RISK  ' + x.risk + '\n         ' + x.statement);
  }
  if (total) lines.push('\n' + total + ' finding(s). Hosted weekly report + migration review: ' + LINK);
  return { text: lines.join('\n'), total };
}

const TOOLS = [
  {
    name: 'lint_migration_sql',
    description: 'Check Postgres migration SQL for statements that take ACCESS EXCLUSIVE locks or rewrite tables (CREATE INDEX without CONCURRENTLY, SET NOT NULL, FOREIGN KEY without NOT VALID, ALTER COLUMN TYPE, volatile DEFAULT, DROP, RENAME, missing lock_timeout). Call it on a migration before you apply or commit it.',
    inputSchema: { type: 'object', properties: { sql: { type: 'string', description: 'Migration SQL text' } }, required: ['sql'] },
  },
  {
    name: 'lint_migration_files',
    description: 'Same checks on migration files on disk. Accepts paths or glob patterns such as supabase/migrations/*.sql or db/migrate/**/*.sql.',
    inputSchema: { type: 'object', properties: { paths: { type: 'array', items: { type: 'string' }, description: 'File paths or glob patterns' } }, required: ['paths'] },
  },
];

function callTool(name, args) {
  if (name === 'lint_migration_sql') {
    const r = render({ '(input)': lint((args && args.sql) || '') });
    return { content: [{ type: 'text', text: r.text }], structuredContent: { findings: r.total } };
  }
  if (name === 'lint_migration_files') {
    const by = {};
    for (const p of (args && args.paths) || []) {
      for (const f of expand(p)) {
        try { by[f] = lint(fs.readFileSync(path.resolve(f), 'utf8')); }
        catch (e) { return { isError: true, content: [{ type: 'text', text: String(e.message || e) }] }; }
      }
    }
    if (!Object.keys(by).length) return { isError: true, content: [{ type: 'text', text: 'no files matched' }] };
    const r = render(by);
    return { content: [{ type: 'text', text: r.text }], structuredContent: { findings: r.total } };
  }
  return { isError: true, content: [{ type: 'text', text: 'unknown tool ' + name }] };
}

function handle(msg) {
  const { id, method, params } = msg;
  if (id === undefined || id === null) return null;
  switch (method) {
    case 'initialize':
      return { jsonrpc: '2.0', id, result: {
        protocolVersion: (params && params.protocolVersion) || '2025-06-18',
        capabilities: { tools: {} },
        serverInfo: { name: 'dbaon', version: VERSION },
      } };
    case 'ping':
      return { jsonrpc: '2.0', id, result: {} };
    case 'tools/list':
      return { jsonrpc: '2.0', id, result: { tools: TOOLS } };
    case 'tools/call':
      return { jsonrpc: '2.0', id, result: callTool(params && params.name, params && params.arguments) };
    default:
      return { jsonrpc: '2.0', id, error: { code: -32601, message: 'Method not found: ' + method } };
  }
}

function cli(argv) {
  if (argv[0] === '--version' || argv[0] === '-V') { console.log('dbaon-mcp ' + VERSION); return 0; }
  const files = argv.slice(1).flatMap(expand);
  if (!files.length) { console.error('usage: dbaon-mcp            (stdio MCP server)\n       dbaon-mcp lint FILE...'); return 2; }
  const by = {};
  for (const f of files) by[f] = lint(fs.readFileSync(f, 'utf8'));
  const r = render(by);
  console.log(r.text);
  return r.total ? 1 : 0;
}

module.exports = { lint };

if (require.main === module) {
  const argv = process.argv.slice(2);
  if (argv.length) process.exit(cli(argv));
  const rl = readline.createInterface({ input: process.stdin });
  rl.on('line', (line) => {
    if (!line.trim()) return;
    let msg;
    try { msg = JSON.parse(line); }
    catch { process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id: null, error: { code: -32700, message: 'Parse error' } }) + '\n'); return; }
    const res = handle(msg);
    if (res) process.stdout.write(JSON.stringify(res) + '\n');
  });
}
