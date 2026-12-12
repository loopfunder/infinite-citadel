import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { Box3, Matrix4, Vector3 } from '../vendor/three.mjs';
import { parseAndCheckGltfText } from '../src/gltf-policy.js';
import {
  AUTO_TOUR_WAYPOINTS, chamberNode, chamberCrawlView, chamberLinks, sampleAutoTour,
} from '../src/dungeon-graph.js';

const links = chamberLinks().filter(e => ['p001:p002', 'p002:p003'].includes(e.key));

test('tour turns without losing the horizon or snapping between headings', () => {
  let previous;
  for (let i = 0; i < AUTO_TOUR_WAYPOINTS.length; i++) {
    for (let j = 0; j <= 120; j++) {
      const { eye, look } = sampleAutoTour(i, j / 120, links);
      const direction = new Vector3(...look).sub(new Vector3(...eye)).normalize();
      assert.ok(Math.abs(direction.y) < .5, 'camera aims at the ceiling');
      if (previous) assert.ok(previous.angleTo(direction) < .055, 'abrupt change in direction');
      previous = direction;
    }
  }
});

// The viewer uses 56° vertical FOV and a 35 cm near plane. Include the
// corners of a 2.42:1 frame, where the first low pendulum used to clip.
function camera(eye, look) {
  const h = .35 * Math.tan(28 * Math.PI / 180);
  const w = 2.42 * h;
  const view = new Matrix4().lookAt(eye, look, new Vector3(0, 1, 0)).setPosition(eye).invert();
  const panel = new Box3(new Vector3(-w, -h, -.351), new Vector3(w, h, -.349));
  const face = { a: new Vector3(), b: new Vector3(), c: new Vector3() };
  const clips = tri => {
    face.a.copy(tri.a).applyMatrix4(view);
    face.b.copy(tri.b).applyMatrix4(view);
    face.c.copy(tri.c).applyMatrix4(view);
    return panel.intersectsTriangle(face);
  };
  return { eye, clips };
}

function routeFor(id) {
  const node = chamberNode(id);
  const { x, y, z, walkY } = node;
  const focus = chamberCrawlView(node);
  const start = new Vector3(focus.x - x, focus.y - y, focus.z - z);
  const samples = [];
  const turns = id === 'p004' ? 24 : 1;
  for (let i = 0; i < turns; i++) {
    const yaw = focus.yaw + i * 2 * Math.PI / turns;
    const direction = new Vector3(Math.sin(yaw), Math.tan(focus.pitch), Math.cos(yaw));
    samples.push(camera(start, start.clone().add(direction)));
  }
  if (['p001', 'p002', 'p003'].includes(id)) {
    const origin = new Vector3(x, y, z);
    for (const [i, a] of AUTO_TOUR_WAYPOINTS.entries()) {
      const b = AUTO_TOUR_WAYPOINTS[(i + 1) % AUTO_TOUR_WAYPOINTS.length];
      const steps = Math.ceil(new Vector3(...a.pos).distanceTo(new Vector3(...b.pos)) * 16);
      for (let k = 0; k < steps; k++) {
        const { eye, look } = sampleAutoTour(i, k / steps, links);
        if (Math.abs(eye[2] - z) > 14) continue;
        samples.push(camera(new Vector3(...eye).sub(origin), new Vector3(...look).sub(origin)));
      }
    }
    return samples;
  }

  // Side rooms have no auto-tour. Test both sides of the laboratory
  // bench, its southern doorway, and the open aisle around the forge.
  const aisles = {
    p004: [
      [[start.x, start.z], [0, -4.42]],
      [[-8.5, 1.6], [8.5, 1.6]],
      [[0, 1.6], [0, 8.5]],
    ],
    p006: [[[0, -8.5], [0, -4.46], [5.7, -4.46], [5.7, 4.4], [0, 8.5]]],
  };
  for (const path of aisles[id] ?? [[[0, -8.5], [0, 8.5]]]) {
    const points = path.map(([a, b]) => new Vector3(a, walkY, b));
    for (let j = 1; j < points.length; j++) {
      const a = points[j - 1];
      const b = points[j];
      const steps = Math.ceil(a.distanceTo(b) * 10);
      for (let i = 0; i <= steps; i++) samples.push({ eye: a.clone().lerp(b, i / steps) });
    }
  }
  return samples;
}

const manifest = JSON.parse(readFileSync(new URL('../tools/interiors-manifest.json', import.meta.url)));
const hash = path => createHash('sha256').update(readFileSync(path)).digest('hex');

function inspect(doc, record, samples) {
  const buffers = doc.buffers.map(b => Buffer.from(b.uri.split(',')[1], 'base64'));
  const added = new Box3();
  const original = new Box3();
  const radius = .42;
  const route = new Box3().setFromPoints(samples.map(s => s.eye));
  const side = new Vector3().setScalar(2 * radius);
  const volume = new Box3();
  const ab = new Vector3();
  const ac = new Vector3();
  const box = new Box3();
  let faces = 0;
  let flat = 0;
  const hits = [null, null];

  // Read the final embedded geometry independently of the Blender writer.
  function read(index, componentType, type, elementSize) {
    const a = doc.accessors[index];
    assert.equal(a.type, type);
    assert.equal(a.componentType, componentType);
    const view = doc.bufferViews[a.bufferView];
    const b = buffers[view.buffer];
    const stride = view.byteStride ?? elementSize;
    const start = (view.byteOffset ?? 0) + (a.byteOffset ?? 0);
    return { b, count: a.count, offset: i => start + i * stride };
  }

  for (const n of doc.scenes[0].nodes) {
    const node = doc.nodes[n];
    const transform = new Matrix4();
    if (node.matrix) transform.fromArray(node.matrix);
    if (node.translation) transform.makeTranslation(...node.translation);
    assert.ok(!(node.children || node.rotation || node.scale));
    const detail = n >= record.originalCounts.nodes;
    const mesh = doc.meshes[node.mesh];
    for (const p of mesh.primitives) {
      const data = read(p.attributes.POSITION, 5126, 'VEC3', 12);
      const idx = read(p.indices, 5123, 'SCALAR', 2);
      const verts = [];
      for (let v = 0; v < data.count; v++) {
        const o = data.offset(v);
        const pt = new Vector3(data.b.readFloatLE(o), data.b.readFloatLE(o + 4), data.b.readFloatLE(o + 8));
        pt.applyMatrix4(transform);
        assert.ok(Number.isFinite(pt.lengthSq()));
        (detail ? added : original).expandByPoint(pt);
        verts.push(pt);
      }
      const at = i => verts[idx.b.readUInt16LE(idx.offset(i))];
      for (let i = 0; i < idx.count; i += 3) {
        const tri = { a: at(i), b: at(i + 1), c: at(i + 2) };
        if (detail) {
          faces++;
          if (ab.subVectors(tri.b, tri.a).cross(ac.subVectors(tri.c, tri.a)).lengthSq() < 1e-20) flat++;
        }
        box.makeEmpty().expandByPoint(tri.a).expandByPoint(tri.b).expandByPoint(tri.c).expandByScalar(.65);
        if (!box.intersectsBox(route)) continue;
        for (const { eye, clips } of samples) {
          if (!box.containsPoint(eye)) continue;
          const contact = volume.setFromCenterAndSize(eye, side).intersectsTriangle(tri);
          if (!contact && !clips?.(tri)) continue;
          const k = detail ? 1 : 0;
          hits[k] ??= { mesh: mesh.name, eye: eye.toArray(), contact };
        }
      }
    }
  }
  return { original, added, faces, flat, hits };
}

for (const [id, record] of Object.entries(manifest.rooms)) {
  test(id + ' preserves its source, extent and camera route', (t) => {
    const path = name => new URL('../parts/' + id + '/' + name, import.meta.url);
    assert.equal(hash(path('part.json')), record.creditSHA256);
    assert.equal(existsSync(path('build.py')) ? hash(path('build.py')) : null, record.sourceSHA256);
    const file = readFileSync(path('part.gltf'));
    assert.ok(file.length <= 2_095_000);
    const { doc } = parseAndCheckGltfText(file.toString());
    assert.equal(doc.buffers.length, 2);
    assert.equal(doc.buffers[1].name, 'Architectural details');
    const base = Buffer.from(doc.buffers[0].uri.split(',')[1], 'base64');
    assert.equal(createHash('sha256').update(base).digest('hex'), record.bufferSHA256);
    const samples = routeFor(id);
    assert.ok(samples.length > 150);
    const { original, added, faces, flat, hits } = inspect(doc, record, samples);
    t.diagnostic(faces + ' added triangles, ' + samples.length + ' camera positions');
    const lift = record.liftMetres ?? 0;
    const bounds = [
      original.min.x, original.max.x, -original.max.z, -original.min.z,
      original.min.y - lift, original.max.y - lift,
    ];
    assert.ok(bounds.every((v, i) => Math.abs(v - record.boundsXYZ[i]) < 1e-5));
    assert.ok(faces > 0);
    assert.ok(Math.abs(original.min.y) < 1e-6, id + ' must stand at ground level');
    assert.ok(original.clone().expandByScalar(.0001).containsBox(added));
    assert.equal(flat, 0);
    assert.deepEqual(hits, [null, null]);
  });
}
