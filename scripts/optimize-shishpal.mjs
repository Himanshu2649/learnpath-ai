// Regenerates the three optimized Shishpal models from the original, untouched GLB.
// Usage: npm run optimize:shishpal [-- path/to/original.glb]
// Default source: ../../assets/shishpal.glb (the project's original 15 MB model).
import { execFileSync } from 'node:child_process';
import { existsSync, statSync } from 'node:fs';
import { resolve } from 'node:path';

const src = resolve(process.argv[2] || process.env.SHISHPAL_SRC || '../../assets/shishpal.glb');
if (!existsSync(src)) { console.error(`Original model not found: ${src}`); process.exit(1); }
const out = resolve('public/shishpal');
const common = ['--compress', 'meshopt', '--texture-compress', 'webp'];
// lock-border keeps UV seams intact so the baked texture does not tear.
const variants = {
  'shishpal-high.glb': ['--texture-size', '2048', '--simplify', 'false'],
  'shishpal-balanced.glb': ['--texture-size', '1024', '--simplify-ratio', '0.5', '--simplify-error', '0.0005', '--simplify-lock-border', 'true'],
  'shishpal-low.glb': ['--texture-size', '512', '--simplify-ratio', '0.2', '--simplify-error', '0.002', '--simplify-lock-border', 'true'],
};
for (const [file, args] of Object.entries(variants)) {
  const dest = resolve(out, file);
  if (dest === src) throw new Error('Refusing to overwrite the original model.');
  execFileSync('npx', ['gltf-transform', 'optimize', src, dest, ...common, ...args], { stdio: 'inherit' });
  console.log(`${file}: ${(statSync(dest).size / 1e6).toFixed(2)} MB`);
}
