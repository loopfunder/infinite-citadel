import test from 'node:test';
import assert from 'node:assert/strict';
import {
  AUTO_TOUR_WAYPOINTS,
  THRESHOLD,
  chamberLinks,
  exteriorLightScale,
  thresholdDeckTop,
  tourEyeFloor,
} from '../src/dungeon-graph.js';

const spineThresholds = chamberLinks().filter((e) => e.type === 'horizontal' && ['p001:p002', 'p002:p003'].includes(e.key));

// The tour path exactly as the viewer walks it (smoothstep between waypoints).
function tourSamples(step = 0.01) {
  const out = [];
  const n = AUTO_TOUR_WAYPOINTS.length;
  for (let p = 0; p < n; p += step) {
    const i0 = Math.floor(p);
    const w0 = AUTO_TOUR_WAYPOINTS[i0];
    const w1 = AUTO_TOUR_WAYPOINTS[(i0 + 1) % n];
    const t = p - i0;
    const s = t * t * (3 - 2 * t);
    out.push(w0.pos.map((v, k) => v + (w1.pos[k] - v) * s));
  }
  return out;
}

test('cistern thresholds sit higher than ordinary ones', () => {
  assert.equal(spineThresholds.length, 2);
  for (const e of spineThresholds) assert.equal(thresholdDeckTop(e), THRESHOLD.cisternDeckY);
  const plain = chamberLinks().find((e) => e.key === 'p001:p004');
  assert.equal(thresholdDeckTop(plain), THRESHOLD.deckY);
});

test('the auto-tour camera keeps head room over every threshold deck it crosses', () => {
  let crossings = 0;
  for (const [x, y, z] of tourSamples()) {
    const floor = tourEyeFloor(x, z, spineThresholds);
    const eye = Math.max(y, floor);
    for (const e of spineThresholds) {
      const along = Math.abs((e.axis === 'x' ? x - e.mid.x : z - e.mid.z));
      const across = Math.abs((e.axis === 'x' ? z - e.mid.z : x - e.mid.x));
      if (across > THRESHOLD.width / 2) continue;
      if (along <= THRESHOLD.span / 2 - 1.2) {
        crossings++;
        const curbTop = thresholdDeckTop(e) + THRESHOLD.curbHeight;
        assert.ok(eye - curbTop >= 1.4, `eye ${eye.toFixed(2)} only ${(eye - curbTop).toFixed(2)} m over the curbs at z=${z.toFixed(1)}`);
      }
    }
    // Off the decks the camera is still inside a chamber doorway (portcullis, lintel): the lift must
    // not push it up into them.
    const offDecks = spineThresholds.every((e) => Math.abs(e.axis === 'x' ? x - e.mid.x : z - e.mid.z) >= THRESHOLD.span / 2 + 0.3);
    if (offDecks) assert.ok(eye - y <= 0.3, `lifted ${(eye - y).toFixed(2)} m inside a doorway at z=${z.toFixed(1)}`);
  }
  assert.ok(crossings > 20, 'the tour really does cross the thresholds');
});

test('away from thresholds the tour keeps its own eye height', () => {
  assert.equal(tourEyeFloor(0, -15, spineThresholds), 0);
  assert.equal(tourEyeFloor(0, 28, spineThresholds), 0, 'mid-cistern');
  // The lift ramps in rather than jumping.
  const a = tourEyeFloor(0, 14 - THRESHOLD.span / 2 + 0.2, spineThresholds);
  const b = tourEyeFloor(0, 14 - THRESHOLD.span / 2 + 0.9, spineThresholds);
  const c = tourEyeFloor(0, 14, spineThresholds);
  assert.ok(a < b && b <= c, `${a} < ${b} <= ${c}`);
});

test('exterior views get more fill light the farther the camera pulls back', () => {
  const near = exteriorLightScale(20);
  const mid = exteriorLightScale(90);
  const far = exteriorLightScale(200);
  assert.deepEqual(near, { fill: 1, key: 1, exposure: 1 });
  assert.ok(mid.fill > 1 && mid.fill < far.fill);
  assert.ok(far.fill >= 3 && far.fill <= 3.6, `fill ${far.fill}`);
  assert.ok(far.exposure >= 1.5 && far.exposure <= 1.7);
  assert.ok(far.key > 1 && far.key < far.fill);
});
