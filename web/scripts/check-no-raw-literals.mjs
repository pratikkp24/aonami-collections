#!/usr/bin/env node
/**
 * Raw-literal guard (§0.1 non-negotiable).
 * Fails the build if component code in src/ hardcodes a color hex, px font-size, or px spacing.
 * The ONE allowed home for literal token values is src/design/ (tokens) and *.css (the token mirror).
 *
 * All UI must consume tokens via Tailwind utilities / CSS variables / imports from src/design.
 */
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';

const ROOT = new URL('../src', import.meta.url).pathname;
const ALLOW_DIRS = ['design']; // token source of truth
const HEX = /#[0-9a-fA-F]{3,8}\b/;
const PX = /\b\d{1,4}px\b/;

/** @type {string[]} */
const violations = [];

function walk(dir) {
  for (const name of readdirSync(dir)) {
    const full = join(dir, name);
    const rel = relative(ROOT, full);
    if (ALLOW_DIRS.some((d) => rel === d || rel.startsWith(d + '/'))) continue;
    const st = statSync(full);
    if (st.isDirectory()) {
      walk(full);
    } else if (/\.(ts|tsx)$/.test(name) && !name.endsWith('.css')) {
      scan(full, rel);
    }
  }
}

function scan(full, rel) {
  const lines = readFileSync(full, 'utf8').split('\n');
  lines.forEach((line, i) => {
    // Ignore comments.
    const code = line.replace(/\/\/.*$/, '');
    if (HEX.test(code)) violations.push(`${rel}:${i + 1}  raw color literal → ${line.trim()}`);
    else if (PX.test(code)) violations.push(`${rel}:${i + 1}  raw px literal → ${line.trim()}`);
  });
}

walk(ROOT);

if (violations.length) {
  console.error('✗ Raw design literals found in component code (use tokens):\n');
  for (const v of violations) console.error('  ' + v);
  console.error(`\n${violations.length} violation(s). Move values into src/design/tokens.ts.`);
  process.exit(1);
}
console.log('✓ No raw design literals in src/ component code.');
