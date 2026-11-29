// Saves what the frontend's "Export data" button would download for a fresh demo state
// (JSON.stringify(state) of createSeed()), so the backend's one-time import is tested against the
// real localStorage shape. Dates are relative to today, so tests only rely on structure.
//
//   node backend/scripts/generate_local_export_fixture.mjs      (from the repo root)
import { writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createSeed } from '../../src/data.js';

const here = dirname(fileURLToPath(import.meta.url));
writeFileSync(join(here, '..', 'tests', 'fixtures', 'local_export.json'),
  `${JSON.stringify(createSeed(), null, 1)}\n`);
