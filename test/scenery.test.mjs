import test from 'node:test';
import assert from 'node:assert/strict';
import * as T from '../vendor/three.mjs';

test('the undercroft extends below the bottom tier and stays below the walkways', async () => {
  const stage = await import('../src/scenery.js').catch((e) => {
    if (e.code !== 'ERR_MODULE_NOT_FOUND') throw e;
  });
  assert.ok(stage?.buildScenery, 'missing environmental geometry');
  const group = stage.buildScenery(5);
  const box = new T.Box3().setFromObject(group);
  assert.ok(box.min.y < -35 && box.max.y < -18);
  let draws = 0;
  group.traverse((mesh) => {
    if (!mesh.isMesh) return;
    draws++;
    if (!mesh.isInstancedMesh) return;
    for (let i = 0; i < mesh.count; i++) {
      const m = new T.Matrix4();
      mesh.getMatrixAt(i, m);
      assert.ok(m.determinant() > 0, 'finite, non-degenerate instance');
    }
  });
  assert.ok(draws > 0 && draws <= 18, 'bounded scenery draw calls');
});

test('a hidden blueprint cannot intercept a click meant for a completed chamber', async () => {
  const stage = await import('../src/scenery.js');
  const plan = new T.Group();
  const hit = new T.Mesh(new T.BoxGeometry(), new T.MeshBasicMaterial({ visible: false }));
  plan.add(hit);
  plan.visible = false;
  assert.equal(stage.canPick(hit), false);
  plan.visible = true;
  assert.equal(stage.canPick(hit), true);
});

test('the firefalls is batched and has finite bounds', async () => {
  const { buildScenery } = await import('../src/scenery.js');
  const scene = buildScenery(5);
  const batch = scene.children.find((child) => child.material?.name === 'firefalls');
  assert.ok(batch?.isInstancedMesh && batch.count > 6);
  const box = new T.Box3().setFromObject(batch);
  assert.ok(!box.isEmpty() && Number.isFinite(box.min.x + box.max.y + box.min.z));
});

test('the glowing sluices leave the walking surface clear', async () => {
  const { sluices } = await import('../src/scenery.js');
  const { model, update } = sluices();
  update(1.25);
  const body = model.children.filter((x) => !x.material.transparent);
  assert.ok(body.length > 0 && body.every((x) => new T.Box3().setFromObject(x).max.y < 0));
});
