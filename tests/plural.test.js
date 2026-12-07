// "1 lesson", not "1 lessons": the count helper, and a guard against the old pattern coming back.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { plural } from '../src/plural.js';

test('plural picks the singular only for exactly one', () => {
  assert.equal(plural(1, 'lesson'), '1 lesson');
  assert.equal(plural(0, 'lesson'), '0 lessons');
  assert.equal(plural(2, 'module'), '2 modules');
  assert.equal(plural('1', 'minute'), '1 minute');
  assert.equal(plural(1.5, 'minute'), '1.5 minutes');
  assert.equal(plural(3, 'quiz', 'quizzes'), '3 quizzes');
});

test('no template prints a bare count before a plural noun', () => {
  const files = [];
  const walk = (dir) => readdirSync(dir, { withFileTypes: true }).forEach((d) =>
    d.isDirectory() ? walk(join(dir, d.name)) : d.name.endsWith('.js') && files.push(join(dir, d.name)));
  walk(fileURLToPath(new URL('../src', import.meta.url)));
  const offenders = files.flatMap((f) => readFileSync(f, 'utf8').split('\n')
    .flatMap((line, i) => [...line.matchAll(/\}\s(lessons|modules|minutes|questions|videos)\b/g)]
      .map(() => `${f}:${i + 1}`)));
  assert.deepEqual(offenders, []);
});
