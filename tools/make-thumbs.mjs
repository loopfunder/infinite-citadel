// Deterministic SVG dungeon chamber blueprint generator for all 30 Infinite Citadel rooms.
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chamberNode } from '../src/dungeon-graph.js';
import { isMainModule } from './desk-check/lib/common.mjs';

const ROOT = fileURLToPath(new URL('..', import.meta.url));

const TIER_PALETTES = {
  starter: { stroke: '#4fd1a5', fill: '#142a26', accent: '#f0a64b', badge: '#2f8b73' },
  standard: { stroke: '#e89b48', fill: '#2a1f16', accent: '#5fd4b3', badge: '#c9732e' },
  showcase: { stroke: '#e27aa0', fill: '#2b1623', accent: '#f2b154', badge: '#a6496b' },
};

function esc(s) {
  return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function chamberPlanMotif(item, pal) {
  const s = `${item.title} ${item.detail?.summary || ''}`.toLowerCase();
  const st = pal.stroke;
  const ac = pal.accent;

  // Portcullis / Gatehouse
  if (/portcullis|gatehouse|guardroom|armory/.test(s)) {
    return `
      <line x1="88" y1="68" x2="152" y2="122" stroke="${st}" stroke-opacity="0.35" stroke-width="0.9" stroke-dasharray="3 3"/>
      <line x1="152" y1="68" x2="88" y2="122" stroke="${st}" stroke-opacity="0.35" stroke-width="0.9" stroke-dasharray="3 3"/>
      <rect x="106" y="54" width="28" height="7" fill="${ac}" fill-opacity="0.35" stroke="${ac}" stroke-width="1"/>
      <rect x="106" y="129" width="28" height="7" fill="${ac}" fill-opacity="0.35" stroke="${ac}" stroke-width="1"/>
      <circle cx="94" cy="70" r="3.2" fill="${ac}"/><circle cx="146" cy="70" r="3.2" fill="${ac}"/>
      <circle cx="94" cy="120" r="3.2" fill="${ac}"/><circle cx="146" cy="120" r="3.2" fill="${ac}"/>`;
  }

  // Cistern / Flooded / Water / Mirror-Pool / Aqueduct / Sea-Cave
  if (/cistern|flooded|water|mirror|aqueduct|tidal|sea-cave/.test(s)) {
    return `
      <rect x="86" y="62" width="68" height="66" rx="3" fill="#103040" stroke="#47a8c9" stroke-opacity="0.6" stroke-width="1"/>
      <rect x="113" y="54" width="14" height="82" fill="${pal.fill}" stroke="${st}" stroke-width="1.2"/>
      <rect x="78" y="88" width="84" height="14" fill="${pal.fill}" stroke="${st}" stroke-width="1.2"/>
      <circle cx="120" cy="95" r="8" fill="${pal.fill}" stroke="${ac}" stroke-width="1.2"/>
      <circle cx="96" cy="72" r="2.6" fill="#5ec9e8"/><circle cx="144" cy="72" r="2.6" fill="#5ec9e8"/>
      <circle cx="96" cy="118" r="2.6" fill="#5ec9e8"/><circle cx="144" cy="118" r="2.6" fill="#5ec9e8"/>`;
  }

  // Pendulum / Clockwork / Gear / Foundry / Forge / Furnace
  if (/pendulum|clockwork|gear|forge|foundry|furnace|siege/.test(s)) {
    return `
      <line x1="120" y1="54" x2="120" y2="136" stroke="${ac}" stroke-width="1.4" stroke-dasharray="4 2"/>
      <circle cx="120" cy="74" r="10" fill="none" stroke="${ac}" stroke-width="1.3"/>
      <circle cx="120" cy="95" r="13" fill="none" stroke="${st}" stroke-width="1.3"/>
      <circle cx="120" cy="116" r="10" fill="none" stroke="${ac}" stroke-width="1.3"/>
      <rect x="86" y="66" width="10" height="14" fill="${st}" fill-opacity="0.28" stroke="${st}" stroke-width="1"/>
      <rect x="144" y="66" width="10" height="14" fill="${st}" fill-opacity="0.28" stroke="${st}" stroke-width="1"/>
      <rect x="86" y="110" width="10" height="14" fill="${st}" fill-opacity="0.28" stroke="${st}" stroke-width="1"/>
      <rect x="144" y="110" width="10" height="14" fill="${st}" fill-opacity="0.28" stroke="${st}" stroke-width="1"/>`;
  }

  // Rotunda / Octagonal / Shaft / Reliquary / Belfry
  if (/rotunda|shaft|reliquary|belfry|observatory|dome/.test(s)) {
    return `
      <polygon points="104,58 136,58 156,78 156,112 136,132 104,132 84,112 84,78" fill="${pal.fill}" stroke="${st}" stroke-width="1.3"/>
      <circle cx="120" cy="95" r="21" fill="none" stroke="${ac}" stroke-width="1.2" stroke-dasharray="3 2"/>
      <circle cx="120" cy="95" r="7" fill="${ac}" fill-opacity="0.35" stroke="${ac}" stroke-width="1.2"/>`;
  }

  // Crypt / Sarcophagi / Chancel / Throne / Ossuary / Cloister / Vault
  return `
    <line x1="82" y1="58" x2="158" y2="132" stroke="${st}" stroke-opacity="0.32" stroke-width="0.9"/>
    <line x1="158" y1="58" x2="82" y2="132" stroke="${st}" stroke-opacity="0.32" stroke-width="0.9"/>
    <rect x="92" y="68" width="16" height="20" rx="2" fill="${st}" fill-opacity="0.22" stroke="${st}" stroke-width="1"/>
    <rect x="132" y="68" width="16" height="20" rx="2" fill="${st}" fill-opacity="0.22" stroke="${st}" stroke-width="1"/>
    <rect x="92" y="102" width="16" height="20" rx="2" fill="${st}" fill-opacity="0.22" stroke="${st}" stroke-width="1"/>
    <rect x="132" y="102" width="16" height="20" rx="2" fill="${st}" fill-opacity="0.22" stroke="${st}" stroke-width="1"/>
    <circle cx="120" cy="95" r="5" fill="${ac}" fill-opacity="0.5" stroke="${ac}" stroke-width="1.1"/>`;
}

function portalNotches(portals, accent) {
  const parts = [];
  if (portals.includes('N')) parts.push(`<rect x="110" y="48" width="20" height="8" rx="1" fill="#0d1118" stroke="${accent}" stroke-width="1.3"/>`);
  if (portals.includes('S')) parts.push(`<rect x="110" y="134" width="20" height="8" rx="1" fill="#0d1118" stroke="${accent}" stroke-width="1.3"/>`);
  if (portals.includes('W')) parts.push(`<rect x="72" y="85" width="8" height="20" rx="1" fill="#0d1118" stroke="${accent}" stroke-width="1.3"/>`);
  if (portals.includes('E')) parts.push(`<rect x="160" y="85" width="8" height="20" rx="1" fill="#0d1118" stroke="${accent}" stroke-width="1.3"/>`);
  if (portals.includes('UP') || portals.includes('DOWN')) {
    const label = portals.includes('UP') ? '▲' : '▼';
    parts.push(`<circle cx="198" cy="64" r="10" fill="#18202c" stroke="${accent}" stroke-width="1"/><text x="198" y="67.5" text-anchor="middle" font-family="ui-sans-serif,system-ui,sans-serif" font-size="9" fill="${accent}">${label}</text>`);
  }
  return parts.join('');
}

function renderSvg(item, built = false) {
  const tier = item.spec?.tier ?? 'starter';
  const pal = TIER_PALETTES[tier] ?? TIER_PALETTES.starter;
  const node = chamberNode(item.item_id);
  const wingLabel = node ? node.wing.toUpperCase() : 'DUNGEON WING';
  const tierLabel = node ? node.tierLabel.toUpperCase() : 'MAIN NAVE';
  const portals = node?.portals?.length ? node.portals : ['N', 'S', 'E', 'W'];
  const shortTitle = item.title.length > 22 ? `${item.title.slice(0, 21)}…` : item.title;
  const motif = chamberPlanMotif(item, pal);
  const notches = portalNotches(portals, pal.accent);

  return `<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 180" width="240" height="180">
  <defs>
    <clipPath id="hdr"><rect x="10" y="6" width="162" height="22"/></clipPath>
    <pattern id="grid" width="12" height="12" patternUnits="userSpaceOnUse">
      <path d="M 12 0 L 0 0 0 12" fill="none" stroke="#1e2736" stroke-width="0.7"/>
    </pattern>
  </defs>
  <rect width="240" height="180" rx="8" fill="#0e121a" stroke="#293345" stroke-width="1.1"/>
  <rect x="12" y="34" width="216" height="118" rx="4" fill="url(#grid)" stroke="#1d2534" stroke-width="0.8"/>
  <g clip-path="url(#hdr)">
    <text x="12" y="21" font-family="ui-sans-serif,system-ui,sans-serif" font-size="8.6" font-weight="600" fill="#efe8dc">${esc(item.item_id.toUpperCase())} ${esc(shortTitle)}</text>
  </g>
  <rect x="176" y="9" width="54" height="16" rx="8" fill="${pal.badge}"/>
  <text x="203" y="20" text-anchor="middle" font-family="ui-sans-serif,system-ui,sans-serif" font-size="7.3" font-weight="600" fill="#ffffff">${esc(tier.toUpperCase())}</text>
  <line x1="12" y1="30" x2="228" y2="30" stroke="#252f41" stroke-width="1"/>

  <rect x="76" y="52" width="88" height="86" rx="3" fill="${pal.fill}" stroke="${pal.stroke}" stroke-width="1.6"/>
  ${motif}
  ${notches}

  <text x="20" y="50" font-family="ui-monospace,monospace" font-size="6.8" fill="#8b95a6">${esc(tierLabel)}</text>
  <text x="20" y="60" font-family="ui-monospace,monospace" font-size="6.5" fill="#6f7a8d">${esc(portals.join('/'))}</text>
  <text x="220" y="144" text-anchor="end" font-family="ui-monospace,monospace" font-size="6.6" fill="#7c879a">28m PITCH</text>

  <text x="12" y="168" font-family="ui-monospace,monospace" font-size="7.4" fill="#a8b1c2">CHAMBER ${esc(item.item_id.toUpperCase())} · ${esc(wingLabel)}</text>
  <text x="228" y="168" text-anchor="end" font-family="ui-monospace,monospace" font-size="7.4" font-weight="700" fill="${built ? '#f0a64b' : pal.stroke}">${built ? 'BUILT' : 'OPEN'}</text>
</svg>
`;
}

function detectBuiltIds(root) {
  const built = new Set();
  const partsDir = join(root, 'parts');
  if (!existsSync(partsDir)) return built;
  for (const name of readdirSync(partsDir)) {
    if (/^p\d{3}$/.test(name) && existsSync(join(partsDir, name, 'part.gltf'))) {
      built.add(name);
    }
  }
  return built;
}

export function generateAllThumbs(root = ROOT, builtSet = null) {
  const itemsDir = join(root, 'desk/items');
  const thumbsDir = join(root, 'thumbs');
  mkdirSync(thumbsDir, { recursive: true });
  const resolvedBuilt = builtSet instanceof Set ? builtSet : detectBuiltIds(root);
  const files = readdirSync(itemsDir).filter((f) => /^p\d{3}\.json$/.test(f)).sort();
  for (const file of files) {
    const item = JSON.parse(readFileSync(join(itemsDir, file), 'utf8'));
    const isBuilt = resolvedBuilt.has(item.item_id);
    const svg = renderSvg(item, isBuilt);
    writeFileSync(join(thumbsDir, `slot-${item.item_id}.svg`), svg, 'utf8');
  }
  return files.length;
}

if (isMainModule(import.meta)) {
  const n = generateAllThumbs(ROOT);
  console.log(`Generated ${n} dungeon blueprint SVG thumbnails in thumbs/`);
}
