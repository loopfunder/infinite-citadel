import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import * as THREE from '../vendor/three.mjs';
import { DUNGEON_NODES, chamberLinks, chamberNode } from '../src/dungeon-graph.js';

const ROOT = fileURLToPath(new URL('..', import.meta.url));

test('infinite-citadel index, vendored Three.js, and zero innerHTML', () => {
  const idx = JSON.parse(readFileSync(join(ROOT, 'parts/index.json'), 'utf8'));
  assert.equal(idx.project, 'infinite-citadel');
  assert.equal(idx.counts.total, 30);
  assert.equal(idx.counts.built + idx.counts.open, 30);
  assert.equal(existsSync(join(ROOT, 'vendor/three.mjs')), true);
  for (const f of readdirSync(join(ROOT, 'src')).filter((x) => x.endsWith('.js'))) {
    const code = readFileSync(join(ROOT, 'src', f), 'utf8');
    assert.equal(/\.innerHTML\b/.test(code), false, `src/${f} must not use innerHTML`);
  }
});

test('connected dungeon graph covers all 30 unique chambers with valid links', () => {
  assert.equal(DUNGEON_NODES.length, 30);
  const coords = new Set();
  for (let i = 1; i <= 30; i++) {
    const id = `p${String(i).padStart(3, '0')}`;
    const node = chamberNode(id);
    assert.ok(node, `Missing dungeon node for ${id}`);
    const key = `${node.gx},${node.gz},${node.level}`;
    assert.equal(coords.has(key), false, `Duplicate dungeon coordinate ${key}`);
    coords.add(key);
    assert.ok(node.links.length >= 1, `${id} must connect to at least one neighbor`);
  }
  const links = chamberLinks();
  assert.ok(links.length >= 30, 'Dungeon graph should have rich branching connections');
  // BFS connectivity check from p001
  const visited = new Set(['p001']);
  const queue = ['p001'];
  while (queue.length) {
    const cur = chamberNode(queue.shift());
    for (const nb of cur.links) {
      if (!visited.has(nb)) {
        visited.add(nb);
        queue.push(nb);
      }
    }
  }
  assert.equal(visited.size, 30, 'All 30 dungeon chambers must be connected in one graph');
});

test('UI and dungeon blueprint thumbnails contain zero towers-blender leftovers', () => {
  const html = readFileSync(join(ROOT, 'index.html'), 'utf8');
  const app = readFileSync(join(ROOT, 'src/app.js'), 'utf8');
  const viewer = readFileSync(join(ROOT, 'src/viewer3d.js'), 'utf8');
  const forbidden = [
    /Walk avenues/i,
    /Dusk sky/i,
    /\bSkyline\b/,
    /\bAvenue\b/,
    /120 total city plots/i,
    /30×30m LOT/i,
    /All towers shown/i,
    /Empty city grid/i,
    /box_city_credits/,
  ];
  for (const [name, content] of [['index.html', html], ['src/app.js', app], ['src/viewer3d.js', viewer]]) {
    for (const re of forbidden) {
      assert.equal(re.test(content), false, `${name} should not match ${re}`);
    }
  }
  assert.match(html, /Dungeon Crawl/);
  assert.match(html, /Auto-Tour/);
  assert.match(html, /Isometric/);
  assert.match(html, /Gatehouse/);
  assert.match(html, /Cistern/);
  assert.match(html, /Pendulums/);

  for (let i = 1; i <= 30; i++) {
    const id = `p${String(i).padStart(3, '0')}`;
    const svgPath = join(ROOT, `thumbs/slot-${id}.svg`);
    assert.equal(existsSync(svgPath), true, `Missing ${svgPath}`);
    const svg = readFileSync(svgPath, 'utf8');
    assert.match(svg, new RegExp(`CHAMBER ${id.toUpperCase()}`));
    assert.equal(/30×30m LOT|ROW \d+ COL \d+/.test(svg), false, `${svgPath} has legacy lot text`);
  }
});

test('all THREE.* symbols referenced in src/*.js exist in vendor/three.mjs', () => {
  for (const f of readdirSync(join(ROOT, 'src')).filter((x) => x.endsWith('.js'))) {
    const code = readFileSync(join(ROOT, 'src', f), 'utf8');
    for (const m of code.matchAll(/\bTHREE\.([A-Za-z0-9_]+)/g)) {
      const sym = m[1];
      assert.ok(sym in THREE, `src/${f} references THREE.${sym}, missing from vendor/three.mjs`);
    }
  }
});
