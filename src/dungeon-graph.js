// Connected 3D Roguelike Dungeon Graph for Infinite Citadel.
// Places all 30 chambers (p001–p030) in a flush door-to-door interlocking megastructure
// across three vertical tiers (Deep Undercroft, Main Nave, Upper Keep) and five wings.

export const CELL_PITCH = 28;
export const LEVEL_HEIGHT = 18;
export const CHAMBER_FOOTPRINT = 25;
export const CHAMBER_HEIGHT = 14.5;

const TIER_LABELS = {
  '-1': 'Deep Undercroft',
  '0': 'Main Nave',
  '1': 'Upper Keep',
};

// Graph definition: every chamber has unique (gx, gz, level), wing, default floor walk elevation,
// and explicit doorway/shaft connections to adjacent chambers.
const RAW_NODES = [
  // Central Entry Spine (Level 0, gx = 0, gz = 0..5)
  { id: 'p001', gx: 0, gz: 0, level: 0, wing: 'Entry Spine', walkY: 2.5, links: ['p002', 'p013', 'p004'] },
  { id: 'p002', gx: 0, gz: 1, level: 0, wing: 'Entry Spine', walkY: 4.8, links: ['p001', 'p003', 'p008', 'p021'] },
  { id: 'p003', gx: 0, gz: 2, level: 0, wing: 'Entry Spine', walkY: 2.6, links: ['p002', 'p020', 'p009', 'p006'] },
  { id: 'p020', gx: 0, gz: 3, level: 0, wing: 'Entry Spine', walkY: 2.5, links: ['p003', 'p029', 'p007', 'p015', 'p010'] },
  { id: 'p029', gx: 0, gz: 4, level: 0, wing: 'Sanctum Spine', walkY: 2.5, links: ['p020', 'p030', 'p027', 'p025'] },
  { id: 'p030', gx: 0, gz: 5, level: 0, wing: 'Sanctum Spine', walkY: 2.5, links: ['p029'] },

  // West Wing: Garrison, Chasm & Crypts (Level 0, gx = -1..-2)
  { id: 'p013', gx: -1, gz: 0, level: 0, wing: 'West Garrison', walkY: 2.5, links: ['p001', 'p016', 'p008'] },
  { id: 'p016', gx: -2, gz: 0, level: 0, wing: 'West Garrison', walkY: 2.5, links: ['p013', 'p024', 'p018'] },
  { id: 'p008', gx: -1, gz: 1, level: 0, wing: 'West Chasm', walkY: 2.5, links: ['p002', 'p013', 'p024', 'p009'] },
  { id: 'p024', gx: -2, gz: 1, level: 0, wing: 'West Garrison', walkY: 2.5, links: ['p008', 'p016', 'p019'] },
  { id: 'p009', gx: -1, gz: 2, level: 0, wing: 'West Crypts', walkY: 2.5, links: ['p003', 'p008', 'p019', 'p007'] },
  { id: 'p019', gx: -2, gz: 2, level: 0, wing: 'West Crypts', walkY: 2.5, links: ['p009', 'p024'] },
  { id: 'p007', gx: -1, gz: 3, level: 0, wing: 'West Crypts', walkY: 2.5, links: ['p020', 'p009', 'p027', 'p014'] },
  { id: 'p027', gx: -1, gz: 4, level: 0, wing: 'West Crypts', walkY: 2.5, links: ['p029', 'p007'] },

  // East Wing: Alchemy, Forge & Vaults (Level 0, gx = +1..+2)
  { id: 'p004', gx: 1, gz: 0, level: 0, wing: 'East Alchemy', walkY: 2.5, links: ['p001', 'p005', 'p021'] },
  { id: 'p005', gx: 2, gz: 0, level: 0, wing: 'East Forge', walkY: 2.5, links: ['p004', 'p011', 'p012'] },
  { id: 'p021', gx: 1, gz: 1, level: 0, wing: 'East Cistern', walkY: 2.5, links: ['p002', 'p004', 'p011', 'p006'] },
  { id: 'p011', gx: 2, gz: 1, level: 0, wing: 'East Forge', walkY: 2.5, links: ['p021', 'p005', 'p028', 'p017'] },
  { id: 'p006', gx: 1, gz: 2, level: 0, wing: 'East Forge', walkY: 2.5, links: ['p003', 'p021', 'p028', 'p015'] },
  { id: 'p028', gx: 2, gz: 2, level: 0, wing: 'East Forge', walkY: 2.5, links: ['p006', 'p011'] },
  { id: 'p015', gx: 1, gz: 3, level: 0, wing: 'East Sanctum', walkY: 2.5, links: ['p020', 'p006', 'p025', 'p022', 'p023'] },
  { id: 'p022', gx: 2, gz: 3, level: 0, wing: 'East Vaults', walkY: 2.5, links: ['p015', 'p026'] },
  { id: 'p025', gx: 1, gz: 4, level: 0, wing: 'East Sanctum', walkY: 2.5, links: ['p029', 'p015'] },

  // Upper Keep Tier (Level +1, Y = +18 m)
  { id: 'p018', gx: -2, gz: 0, level: 1, wing: 'Upper Belfry', walkY: 2.5, links: ['p016'] },
  { id: 'p012', gx: 2, gz: 0, level: 1, wing: 'Upper Rotunda', walkY: 2.5, links: ['p005', 'p017'] },
  { id: 'p017', gx: 2, gz: 1, level: 1, wing: 'Upper Scriptorium', walkY: 2.5, links: ['p012', 'p011'] },

  // Deep Undercroft Tier (Level -1, Y = -18 m)
  { id: 'p010', gx: 0, gz: 3, level: -1, wing: 'Deep Undercroft', walkY: 2.5, links: ['p020', 'p014', 'p023'] },
  { id: 'p014', gx: -1, gz: 3, level: -1, wing: 'Deep Undercroft', walkY: 2.5, links: ['p007', 'p010'] },
  { id: 'p023', gx: 1, gz: 3, level: -1, wing: 'Deep Undercroft', walkY: 2.5, links: ['p015', 'p010', 'p026'] },
  { id: 'p026', gx: 2, gz: 3, level: -1, wing: 'Deep Undercroft', walkY: 2.5, links: ['p022', 'p023'] },
];

const NODE_MAP = new Map();
for (const raw of RAW_NODES) {
  const x = raw.gx * CELL_PITCH;
  const y = raw.level * LEVEL_HEIGHT;
  const z = raw.gz * CELL_PITCH;
  NODE_MAP.set(raw.id, {
    ...raw,
    x,
    y,
    z,
    tierLabel: TIER_LABELS[String(raw.level)] ?? 'Main Nave',
    portals: [],
  });
}

// Compute cardinal / vertical portal labels for each node
for (const node of NODE_MAP.values()) {
  const dirs = [];
  for (const nbId of node.links) {
    const nb = NODE_MAP.get(nbId);
    if (!nb) continue;
    if (nb.level > node.level) dirs.push('UP');
    else if (nb.level < node.level) dirs.push('DOWN');
    else if (nb.gz < node.gz) dirs.push('N');
    else if (nb.gz > node.gz) dirs.push('S');
    else if (nb.gx > node.gx) dirs.push('E');
    else if (nb.gx < node.gx) dirs.push('W');
  }
  node.portals = dirs;
}

export const DUNGEON_NODES = Object.freeze([...NODE_MAP.values()]);

export function chamberNode(id) {
  return NODE_MAP.get(id) ?? null;
}

export function chamberLinks() {
  const seen = new Set();
  const edges = [];
  for (const a of NODE_MAP.values()) {
    for (const bId of a.links) {
      const b = NODE_MAP.get(bId);
      if (!b) continue;
      const key = a.id < b.id ? `${a.id}:${b.id}` : `${b.id}:${a.id}`;
      if (seen.has(key)) continue;
      seen.add(key);
      const isVertical = a.level !== b.level;
      const axis = isVertical ? 'y' : (a.gx !== b.gx ? 'x' : 'z');
      edges.push({
        key,
        a: a.id,
        b: b.id,
        type: isVertical ? 'vertical' : 'horizontal',
        axis,
        from: a,
        to: b,
        mid: {
          x: (a.x + b.x) * 0.5,
          y: (a.y + b.y) * 0.5,
          z: (a.z + b.z) * 0.5,
        },
      });
    }
  }
  return edges;
}

export function dungeonBounds() {
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  let minZ = Infinity;
  let maxZ = -Infinity;
  for (const n of NODE_MAP.values()) {
    if (n.x - 16 < minX) minX = n.x - 16;
    if (n.x + 16 > maxX) maxX = n.x + 16;
    if (n.y < minY) minY = n.y;
    if (n.y + 18 > maxY) maxY = n.y + 18;
    if (n.z - 16 < minZ) minZ = n.z - 16;
    if (n.z + 16 > maxZ) maxZ = n.z + 16;
  }
  return { minX, maxX, minY, maxY, minZ, maxZ };
}

// Smooth first-person auto-tour waypoints through the connected built chambers (p001 -> p002 -> p003 -> return).
export const AUTO_TOUR_WAYPOINTS = Object.freeze([
  { pos: [0, 2.9, -15.5], look: [0, 3.6, 0], label: 'Approaching Gatehouse Portcullis' },
  { pos: [0, 2.7, -4.5], look: [0, 4.0, 14], label: 'Gatehouse Portcullis Vault' },
  { pos: [0, 3.2, 8.5], look: [0, 4.2, 24], label: 'Crossing North Threshold Arch' },
  { pos: [0, 4.8, 17.5], look: [0, 4.5, 32], label: 'Entering Sunken Cistern Crossing' },
  { pos: [0, 4.9, 28.0], look: [2.2, 4.1, 44], label: 'Sunken Cistern Crossing' },
  { pos: [0, 4.4, 38.5], look: [0, 3.8, 56], label: 'Crossing South Threshold Arch' },
  { pos: [0, 3.1, 47.0], look: [0, 4.2, 62], label: 'Hall of the Iron Pendulums' },
  { pos: [0, 3.0, 56.0], look: [0, 5.2, 69], label: 'Beneath the Iron Pendulums' },
  { pos: [0, 3.4, 67.5], look: [0, 4.2, 56], label: 'Looking Back Through the Pendulums' },
  { pos: [0, 4.8, 34.0], look: [0, 4.4, 18], label: 'Returning Across the Cistern' },
  { pos: [0, 3.1, 10.0], look: [0, 3.8, -8], label: 'Returning Through the Gatehouse' },
]);
