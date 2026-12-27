import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

const app = fs.readFileSync(new URL('../src/App.jsx', import.meta.url), 'utf8');

test('recent cost rows include Q4 for inventory', () => {
  assert.match(app, /\.filter\(r => asNum\(r\.quarter\) > 0\)/);
  assert.doesNotMatch(app, /asNum\(r\.quarter\) < 4/);
});

test('material cost renders only for quarterly basis', () => {
  assert.match(app, /r\.material_cost != null && r\.material_cost_basis === 'quarterly'/);
});
