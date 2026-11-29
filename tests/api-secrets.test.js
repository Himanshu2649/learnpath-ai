// Phase 10A: no backend secret can end up in what the browser downloads.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync, statSync, existsSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = fileURLToPath(new URL('..', import.meta.url));   // decodes spaces in the path
const FORBIDDEN = /GROQ_API_KEY|JWT_SECRET|DATABASE_URL|POSTGRES_PASSWORD|gsk_[A-Za-z0-9]{20,}|BEGIN [A-Z ]*PRIVATE KEY/;

function files(dir, pattern) {
  return readdirSync(dir).flatMap(name => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? files(path, pattern) : pattern.test(name) ? [path] : [];
  });
}

test('Frontend source never mentions backend secrets', () => {
  const offenders = files(join(ROOT, 'src'), /\.(js|css|html)$/).filter(f => FORBIDDEN.test(readFileSync(f, 'utf8')));
  assert.deepEqual(offenders, []);
});

test('The only VITE_ variable in the code and the example is the public API URL', () => {
  const sources = [...files(join(ROOT, 'src'), /\.js$/), join(ROOT, '.env.example')];
  const names = new Set(sources.flatMap(f => readFileSync(f, 'utf8').match(/VITE_[A-Z_]+/g) || []));
  assert.deepEqual([...names], ['VITE_API_URL']);
  const example = readFileSync(join(ROOT, '.env.example'), 'utf8');
  assert.match(example, /^VITE_API_URL=$/m);                 // empty by default: demo mode
});

test('A production build (if present) contains no backend secrets', { skip: !existsSync(join(ROOT, 'dist')) }, () => {
  const offenders = files(join(ROOT, 'dist'), /\.(js|html|css)$/).filter(f => FORBIDDEN.test(readFileSync(f, 'utf8')));
  assert.deepEqual(offenders, []);
});
