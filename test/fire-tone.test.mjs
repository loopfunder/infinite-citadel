import test from 'node:test';
import assert from 'node:assert/strict';
import { fireEmissiveIntensity } from '../src/gltf-loader.js';

// ACES-style curve, close enough to tell orange from white. Three.js scales by exposure / 0.6 first.
function aces(v) {
  const x = v / 0.6;
  return Math.min(1, (x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14));
}

test('a flame authored with emissive strength 6.5-14 is toned down so it stays orange', () => {
  const flame = { r: 1, g: 0.48, b: 0.1 };
  for (const strength of [6.5, 7, 14]) {
    const k = fireEmissiveIntensity(flame, strength);
    assert.ok(k < strength);
    const exposure = 1.16;
    const r = aces(flame.r * k * exposure);
    const g = aces(flame.g * k * exposure);
    const b = aces(flame.b * k * exposure);
    assert.ok(r - b > 0.45, `strength ${strength}: reads as fire, not white (r=${r.toFixed(2)} b=${b.toFixed(2)})`);
    assert.ok(g < 0.8 * r, `still orange rather than yellow-white (g/r=${(g / r).toFixed(2)})`);
    assert.ok(r > 0.7, 'still bright');
  }
});

test('a faint glow still gets the old minimum boost, and nothing is raised past it', () => {
  assert.equal(fireEmissiveIntensity({ r: 0.1, g: 0.05, b: 0 }, 1), 1.8);
  assert.equal(fireEmissiveIntensity({ r: 0, g: 0, b: 0 }, 3), 3);
});

test('a strongly emissive flame material stops picking up torchlight as white', async () => {
  const THREE = await import('../vendor/three.mjs');
  const { toneFlameMaterial } = await import('../src/gltf-loader.js');
  const flame = new THREE.MeshStandardMaterial({ color: new THREE.Color(0.95, 0.42, 0.08), emissive: new THREE.Color(1, 0.48, 0.1), emissiveIntensity: 6.5 });
  toneFlameMaterial(flame);
  assert.ok(flame.emissiveIntensity <= 1.4);
  assert.ok(Math.max(flame.color.r, flame.color.g, flame.color.b) <= 0.05, 'torchlight does not wash it out');
  assert.equal(flame.roughness, 1, 'no white specular highlight from the torch beside it');
  assert.equal(flame.metalness, 0);
  // A stone material with a faint glow is left alone apart from the old minimum boost.
  const stone = new THREE.MeshStandardMaterial({ color: new THREE.Color(0.5, 0.5, 0.5), emissive: new THREE.Color(0.08, 0.04, 0), emissiveIntensity: 1 });
  toneFlameMaterial(stone);
  assert.equal(stone.color.r, 0.5);
  assert.equal(stone.emissiveIntensity, 1.8);
});
