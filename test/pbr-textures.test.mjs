import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';

const ROOT = new URL('..', import.meta.url).pathname;
const PARTS_DIR = join(ROOT, 'parts');

const builtPartDirs = readdirSync(PARTS_DIR, { withFileTypes: true })
  .filter((d) => d.isDirectory() && /^p\d+$/.test(d.name))
  .map((d) => d.name)
  .sort();

test('every chamber build.py _hash2 stays bounded in [0, 1] with non-degenerate variance', () => {
  assert.ok(builtPartDirs.length >= 5, 'expected at least 5 built chambers');
  for (const id of builtPartDirs) {
    const buildPy = join(PARTS_DIR, id, 'build.py');
    if (!existsSync(buildPy)) continue;
    const src = readFileSync(buildPy, 'utf8');
    if (!src.includes('def _hash2')) continue;

    // Extract and evaluate _hash2 alone via Python AST (without importing bpy).
    const probe = `
import ast, json, sys
path = sys.argv[1]
tree = ast.parse(open(path, encoding="utf-8").read(), filename=path)
fn_node = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_hash2"), None)
assert fn_node is not None
ns = {}
exec(compile(ast.Module(body=[fn_node], type_ignores=[]), path, "exec"), ns)
h = ns["_hash2"]
vals = [h(ix, iy, s) for s in (0, 11, 97, 503) for ix in (-17, 0, 1, 7, 128, 999) for iy in (-9, 0, 2, 19, 255)]
print(json.dumps({"min": min(vals), "max": max(vals), "distinct": len(set(round(v, 4) for v in vals))}))
`;
    const run = spawnSync('python3', ['-B', '-c', probe, buildPy], { encoding: 'utf8' });
    assert.equal(run.status, 0, `${id}/build.py _hash2 probe failed: ${run.stderr}`);
    const out = JSON.parse(run.stdout.trim());
    assert.ok(out.min >= 0 && out.max <= 1, `${id}/build.py _hash2 overflowed [0, 1]: min=${out.min}, max=${out.max}`);
    assert.ok(out.distinct >= 40, `${id}/build.py _hash2 produced too few distinct values: ${out.distinct}`);
  }
});

test('every built chamber part.gltf embeds textured non-white-out albedo maps', () => {
  for (const id of builtPartDirs) {
    const gltf = JSON.parse(readFileSync(join(PARTS_DIR, id, 'part.gltf'), 'utf8'));
    const baseColorSources = new Set();
    for (const mat of gltf.materials ?? []) {
      const texIdx = mat?.pbrMetallicRoughness?.baseColorTexture?.index;
      const srcIdx = Number.isInteger(texIdx) ? gltf.textures?.[texIdx]?.source : null;
      if (Number.isInteger(srcIdx)) baseColorSources.add(srcIdx);
    }
    const albedos = (gltf.images ?? []).filter((im, idx) => /albedo/i.test(im.name ?? '') || baseColorSources.has(idx));
    assert.ok(albedos.length > 0, `${id}/part.gltf should embed albedo textures`);
    for (const im of albedos) {
      const byteLen = Number.isInteger(im.bufferView)
        ? gltf.bufferViews?.[im.bufferView]?.byteLength
        : (typeof im.uri === 'string' && im.uri.includes(',') ? Buffer.from(im.uri.slice(im.uri.indexOf(',') + 1), 'base64').length : 0);
      assert.ok(byteLen >= 500, `${id} ${im.name || 'image'} looks degenerate/solid-white (${byteLen} B)`);
    }
  }
});
