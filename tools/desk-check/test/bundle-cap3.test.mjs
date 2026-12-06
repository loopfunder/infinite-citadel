import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { loadProject, matchSlot, readBaseJson } from '../lib/common.mjs';
import { ALLOWED_BUNDLE_FILES, MAX_BUILD_PY_BYTES, MAX_BUNDLE_FILES, verifyPartBundle } from '../tower-part.mjs';

const ROOT = fileURLToPath(new URL('../../../', import.meta.url));
const AST_CHECK = join(ROOT, 'tools/desk-check/ast-check.py');

const p001Item = readBaseJson(join(ROOT, 'desk/items/p001.json'), { unsignedIntegers: false });
const p001Gltf = readFileSync(join(ROOT, 'parts/p001/part.gltf'), 'utf8');
const p001Json = readFileSync(join(ROOT, 'parts/p001/part.json'), 'utf8');
const p001BuildPy = readFileSync(join(ROOT, 'parts/p001/build.py'), 'utf8');

test('bundle constants and desk configuration allow 3-file bundles with build.py', () => {
  assert.equal(MAX_BUNDLE_FILES, 3);
  assert.equal(MAX_BUILD_PY_BYTES, 65536);
  assert.deepEqual([...ALLOWED_BUNDLE_FILES].sort(), ['build.py', 'part.gltf', 'part.json']);

  const kit = readBaseJson(join(ROOT, 'desk/kit.json'), { unsignedIntegers: false });
  assert.deepEqual([...kit.bundleFiles].sort(), ['build.py', 'part.gltf', 'part.json']);

  const project = loadProject(join(ROOT, 'desk/project.json'));
  assert.equal(project.slots[0].max_files, 3);
  assert.ok(matchSlot(project, 'parts/p001/build.py'));
  assert.ok(matchSlot(project, 'parts/p001/part.gltf'));
  assert.ok(matchSlot(project, 'parts/p001/part.json'));
  assert.equal(matchSlot(project, 'parts/p001/other.txt'), null);

  const itemFiles = readdirSync(join(ROOT, 'desk/items')).filter((f) => /^p\d{3}\.json$/.test(f)).sort();
  assert.equal(itemFiles.length, 30);
  for (const f of itemFiles) {
    const item = readBaseJson(join(ROOT, 'desk/items', f), { unsignedIntegers: false });
    assert.equal(item.spec.limits.max_files, 3, `${f} must allow max_files = 3`);
  }
});

test('verifyPartBundle accepts valid 3-file bundle and rejects 4 files or disallowed filenames', () => {
  const valid3 = verifyPartBundle({
    itemId: 'p001',
    spec: p001Item.spec,
    files: [
      { rel: 'build.py', text: p001BuildPy },
      { rel: 'part.gltf', text: p001Gltf },
      { rel: 'part.json', text: p001Json },
    ],
  });
  assert.equal(valid3.accepted, true, valid3.reason);
  assert.equal(valid3.stats.file_count, 3);

  const fourFiles = verifyPartBundle({
    itemId: 'p001',
    spec: p001Item.spec,
    files: [
      { rel: 'build.py', text: p001BuildPy },
      { rel: 'part.gltf', text: p001Gltf },
      { rel: 'part.json', text: p001Json },
      { rel: 'extra.txt', text: 'extra' },
    ],
  });
  assert.equal(fourFiles.accepted, false);
  assert.match(fourFiles.reason, /maximum allowed is 3/);

  const disallowed = verifyPartBundle({
    itemId: 'p001',
    spec: p001Item.spec,
    files: [
      { rel: 'notes.txt', text: 'hello' },
      { rel: 'part.gltf', text: p001Gltf },
      { rel: 'part.json', text: p001Json },
    ],
  });
  assert.equal(disallowed.accepted, false);
  assert.match(disallowed.reason, /disallowed bundle file 'notes\.txt'/);
});

test('verifyPartBundle enforces build.py size, UTF-8, and control character rules', () => {
  const emptyPy = verifyPartBundle({
    itemId: 'p001',
    spec: p001Item.spec,
    files: [
      { rel: 'build.py', text: '' },
      { rel: 'part.gltf', text: p001Gltf },
      { rel: 'part.json', text: p001Json },
    ],
  });
  assert.equal(emptyPy.accepted, false);
  assert.match(emptyPy.reason, /0 bytes/);

  const oversizedPy = verifyPartBundle({
    itemId: 'p001',
    spec: p001Item.spec,
    files: [
      { rel: 'build.py', text: '# ' + 'x'.repeat(MAX_BUILD_PY_BYTES) },
      { rel: 'part.gltf', text: p001Gltf },
      { rel: 'part.json', text: p001Json },
    ],
  });
  assert.equal(oversizedPy.accepted, false);
  assert.match(oversizedPy.reason, /65536 bytes/);

  for (const badText of ['\ufeffdef build(): pass\n', 'def build():\n    s = "\u202e"\n', 'def build():\x00 pass\n']) {
    const res = verifyPartBundle({
      itemId: 'p001',
      spec: p001Item.spec,
      files: [
        { rel: 'build.py', text: badText },
        { rel: 'part.gltf', text: p001Gltf },
        { rel: 'part.json', text: p001Json },
      ],
    });
    assert.equal(res.accepted, false);
    assert.match(res.reason, /disallowed control, bidi, BOM, or zero-width/);
  }
});

test('ast-check.py accepts p001..p005 build.py scripts and blocks forbidden constructs', () => {
  for (const id of ['p001', 'p002', 'p003', 'p004', 'p005']) {
    const run = spawnSync('python3', ['-B', AST_CHECK, join(ROOT, 'parts', id, 'build.py')], { encoding: 'utf8' });
    assert.equal(run.status, 0, `${id}/build.py failed ast-check: ${run.stdout}${run.stderr}`);
    const parsed = JSON.parse(run.stdout);
    assert.equal(parsed.ok, true);
    assert.deepEqual(parsed.errors, []);
  }

  const probe = spawnSync('python3', [
    '-B',
    '-c',
    `import importlib.util, json, sys; spec = importlib.util.spec_from_file_location('ac', sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); print(json.dumps([mod.check_source('import os\\ndef build(): pass'), mod.check_source('def build(): open("x")'), mod.check_source('import bpy\\ndef build(): bpy.ops.wm.quit_blender()')]))`,
    AST_CHECK,
  ], { encoding: 'utf8' });
  assert.equal(probe.status, 0, probe.stderr);
  const results = JSON.parse(probe.stdout);
  for (const r of results) {
    assert.equal(r.ok, false);
    assert.ok(r.errors.length >= 1);
  }
});
