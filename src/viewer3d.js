// Interactive Three.js 3D viewer for Infinite Citadel.
// Renders an interlocking torchlit 3D roguelike dungeon megastructure suspended over an abyssal cavern.
// Supports Orbit, Isometric, Overview, first-person Dungeon Crawl with Auto-Tour, Torchlight/Blueprint lighting,
// PMREM metallic/wet-stone reflections, flickering chamber torchlights, and clickable chamber inspection.
import * as THREE from '../vendor/three.mjs';
import { loadPartModel } from './gltf-loader.js';
import {
  AUTO_TOUR_WAYPOINTS,
  CELL_PITCH,
  CHAMBER_FOOTPRINT,
  CHAMBER_HEIGHT,
  DUNGEON_NODES,
  chamberLinks,
  chamberNode,
  dungeonBounds,
} from './dungeon-graph.js';

const TIER_WIRE_COLORS = {
  starter: 0xe69f3a,
  standard: 0xc9732e,
  showcase: 0xb6526d,
};

const TIER_BLUEPRINT_COLORS = {
  starter: 0x5be2c0,
  standard: 0xf4b252,
  showcase: 0xe7789d,
};

const PRESETS = {
  isometric: { pos: [-56, 48, -28], target: [0, 5.5, 28], mode: 'isometric', fov: 36 },
  orbit: { pos: [-46, 32, -22], target: [0, 5.5, 26], mode: 'orbit', fov: 44 },
  overview: { pos: [-96, 118, -56], target: [2, 2, 54], mode: 'orbit', fov: 42 },
  p001: { pos: [-22, 16, -24], target: [0, 5.5, 0], mode: 'orbit', fov: 44 },
  p002: { pos: [-26, 18, 12], target: [0, 5.5, 28], mode: 'orbit', fov: 44 },
  p003: { pos: [-24, 17, 40], target: [0, 6.0, 56], mode: 'orbit', fov: 44 },
};

function makeEmberTexture() {
  const c = document.createElement('canvas');
  c.width = 64;
  c.height = 64;
  const ctx = c.getContext('2d');
  const g = ctx.createRadialGradient(32, 32, 2, 32, 32, 30);
  g.addColorStop(0, 'rgba(255, 224, 150, 1)');
  g.addColorStop(0.4, 'rgba(255, 138, 42, 0.7)');
  g.addColorStop(1, 'rgba(255, 80, 10, 0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 64, 64);
  return new THREE.CanvasTexture(c);
}

function buildDungeonEnvMap(renderer, blueprint = false) {
  const pmrem = new THREE.PMREMGenerator(renderer);
  pmrem.compileEquirectangularShader();
  const envScene = new THREE.Scene();
  envScene.background = new THREE.Color(blueprint ? 0x263448 : 0x0d1119);

  // Cool moonlight dome panel overhead
  const skyPanel = new THREE.Mesh(
    new THREE.PlaneGeometry(36, 36),
    new THREE.MeshBasicMaterial({
      color: blueprint ? 0xc8ddff : 0x4b6a96,
      side: THREE.DoubleSide,
    }),
  );
  skyPanel.position.set(0, 16, 0);
  skyPanel.rotation.x = Math.PI / 2;
  envScene.add(skyPanel);

  // Warm torchlight reflection strips around the horizon for wet stone & iron gleam
  const warmMat = new THREE.MeshBasicMaterial({
    color: blueprint ? 0xffe4c4 : 0xff9b3d,
    side: THREE.DoubleSide,
  });
  for (let i = 0; i < 4; i++) {
    const angle = (i * Math.PI) / 2 + Math.PI / 4;
    const strip = new THREE.Mesh(new THREE.PlaneGeometry(14, 5), warmMat);
    strip.position.set(Math.cos(angle) * 16, 2.5, Math.sin(angle) * 16);
    strip.lookAt(0, 2.5, 0);
    envScene.add(strip);
  }

  // Cool slate reflection floor
  const floorPanel = new THREE.Mesh(
    new THREE.PlaneGeometry(40, 40),
    new THREE.MeshBasicMaterial({
      color: blueprint ? 0x3b4d63 : 0x181f2b,
      side: THREE.DoubleSide,
    }),
  );
  floorPanel.position.set(0, -12, 0);
  floorPanel.rotation.x = -Math.PI / 2;
  envScene.add(floorPanel);

  const rt = pmrem.fromScene(envScene, 0.04);
  pmrem.dispose();
  return rt;
}

function crawlElevationAt(x, z) {
  // Smoothly track walkway elevation along the Entry Spine (Gatehouse -> Cistern -> Pendulums)
  if (Math.abs(x) < 13) {
    // Cistern walkway centered at z=28 is elevated around y=4.8 (eye level)
    const distCistern = Math.abs(z - 28);
    if (distCistern < 15.5) {
      const t = THREE.MathUtils.clamp(1 - Math.max(0, distCistern - 9.5) / 6.0, 0, 1);
      const smooth = t * t * (3 - 2 * t);
      return THREE.MathUtils.lerp(2.75, 4.85, smooth);
    }
  }
  return 2.75;
}

export function createDungeonViewer({ container, plateLayer, onSelect, onModeChange, onTourStatus }) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x0b0d12);
  scene.fog = new THREE.FogExp2(0x0b0d12, 0.0046);

  const camera = new THREE.PerspectiveCamera(36, 16 / 9, 0.35, 1200);
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.16;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  container.appendChild(renderer.domElement);

  const torchEnvRT = buildDungeonEnvMap(renderer, false);
  const blueprintEnvRT = buildDungeonEnvMap(renderer, true);
  scene.environment = torchEnvRT.texture;

  // Lighting rig: cool moonlight rim + warm cavern bounce + flickering chamber torches
  const hemi = new THREE.HemisphereLight(0x526b94, 0x1a1410, 0.52);
  scene.add(hemi);

  const ambient = new THREE.AmbientLight(0x1f2533, 0.32);
  scene.add(ambient);

  const moonRim = new THREE.DirectionalLight(0x9ec0f0, 1.55);
  moonRim.position.set(-72, 96, -54);
  moonRim.castShadow = true;
  moonRim.shadow.mapSize.set(2048, 2048);
  moonRim.shadow.camera.left = -120;
  moonRim.shadow.camera.right = 120;
  moonRim.shadow.camera.top = 120;
  moonRim.shadow.camera.bottom = -120;
  moonRim.shadow.camera.near = 10;
  moonRim.shadow.camera.far = 360;
  moonRim.shadow.bias = -0.0005;
  scene.add(moonRim);

  const warmFill = new THREE.DirectionalLight(0xffb46b, 0.58);
  warmFill.position.set(68, 42, 86);
  scene.add(warmFill);

  const abyssGlow = new THREE.PointLight(0x274060, 40, 220, 1.6);
  abyssGlow.position.set(0, -34, 42);
  scene.add(abyssGlow);

  // Abyssal cavern understructure & distant basalt pillars
  const abyssGroup = new THREE.Group();
  scene.add(abyssGroup);

  const basaltMat = new THREE.MeshStandardMaterial({
    color: 0x1a1d24,
    roughness: 0.92,
    metalness: 0.08,
  });
  const trimStoneMat = new THREE.MeshStandardMaterial({
    color: 0x2c303a,
    roughness: 0.84,
    metalness: 0.14,
  });
  const ironMat = new THREE.MeshStandardMaterial({
    color: 0x35383f,
    roughness: 0.52,
    metalness: 0.74,
  });
  const flameMat = new THREE.MeshBasicMaterial({ color: 0xffb347 });

  // Deep abyssal floor mist-plane far below the megastructure
  const abyssFloor = new THREE.Mesh(
    new THREE.PlaneGeometry(900, 900),
    new THREE.MeshStandardMaterial({ color: 0x07090e, roughness: 0.95, metalness: 0.1 }),
  );
  abyssFloor.rotation.x = -Math.PI / 2;
  abyssFloor.position.y = -76;
  abyssGroup.add(abyssFloor);

  // Subtle architectural cavern pillars framing the void around the citadel
  const spireGeo = new THREE.CylinderGeometry(3.2, 8.8, 120, 7);
  const spireCoords = [
    [-92, -32], [94, -26], [-108, 48], [106, 52],
    [-96, 134], [98, 140], [-36, 178], [44, 182],
    [0, -64], [-64, 96], [76, 108],
  ];
  for (const [sx, sz] of spireCoords) {
    const spire = new THREE.Mesh(spireGeo, basaltMat);
    spire.position.set(sx, -24 + ((Math.abs(sx * 7 + sz * 3) % 18) - 9), sz);
    spire.rotation.y = (sx + sz) * 0.13;
    abyssGroup.add(spire);
  }

  // Drifting warm ember particles rising from the abyssal forge/torches
  const emberCount = 180;
  const emberPos = new Float32Array(emberCount * 3);
  const emberSpeeds = new Float32Array(emberCount);
  for (let i = 0; i < emberCount; i++) {
    emberPos[i * 3] = (Math.random() - 0.5) * 140;
    emberPos[i * 3 + 1] = Math.random() * 44 - 16;
    emberPos[i * 3 + 2] = Math.random() * 170 - 25;
    emberSpeeds[i] = 0.015 + Math.random() * 0.032;
  }
  const emberGeo = new THREE.BufferGeometry();
  emberGeo.setAttribute('position', new THREE.BufferAttribute(emberPos, 3));
  const emberMat = new THREE.PointsMaterial({
    size: 0.72,
    map: makeEmberTexture(),
    transparent: true,
    opacity: 0.75,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    color: 0xffa84c,
  });
  const embers = new THREE.Points(emberGeo, emberMat);
  scene.add(embers);

  // Containers for dynamic dungeon graph elements
  const dungeonRoot = new THREE.Group();
  scene.add(dungeonRoot);
  const connectorsGroup = new THREE.Group();
  dungeonRoot.add(connectorsGroup);

  const builtGroups = new Map();
  const openWireframes = new Map();
  const plateEls = new Map();
  const pickTargets = [];
  const torchLights = [];
  const torchFlames = [];
  const bounds = dungeonBounds();

  function addSupportFoundation(node, isBuilt) {
    const g = new THREE.Group();
    g.position.set(node.x, node.y, node.z);
    if (isBuilt) {
      // Heavy stepped stone plinth & deep buttress pier plunging into the abyss
      const plinth = new THREE.Mesh(new THREE.BoxGeometry(25.4, 2.2, 25.4), trimStoneMat);
      plinth.position.y = -1.1;
      plinth.receiveShadow = true;
      g.add(plinth);

      const core = new THREE.Mesh(new THREE.BoxGeometry(16, 72, 16), basaltMat);
      core.position.y = -38;
      g.add(core);

      const buttressGeo = new THREE.BoxGeometry(3.2, 54, 3.2);
      for (const [bx, bz] of [[-9.5, -9.5], [9.5, -9.5], [-9.5, 9.5], [9.5, 9.5]]) {
        const b = new THREE.Mesh(buttressGeo, trimStoneMat);
        b.position.set(bx, -28, bz);
        g.add(b);
      }
    } else if (node.level === 0) {
      // Subtle abyssal foundation column outline under open main-nave slots
      const col = new THREE.Mesh(new THREE.CylinderGeometry(1.4, 2.6, 48, 6), basaltMat);
      col.position.y = -24.5;
      g.add(col);
    }
    abyssGroup.add(g);
  }

  function addChamberTorches(node) {
    // Place warm flickering torchlights inside & at the arch thresholds of each built chamber
    const localPositions = node.id === 'p002'
      ? [
        [0, 6.2, 0, 58, 34],
        [-7.5, 5.2, -7.5, 28, 22],
        [7.5, 5.2, 7.5, 28, 22],
      ]
      : [
        [0, 5.4, 0, 54, 34],
        [-6.5, 4.4, -7.5, 26, 22],
        [6.5, 4.4, 7.5, 26, 22],
      ];

    localPositions.forEach(([lx, ly, lz, baseIntensity, distance], idx) => {
      const pt = new THREE.PointLight(0xff9238, baseIntensity, distance, 1.5);
      pt.position.set(node.x + lx, node.y + ly, node.z + lz);
      scene.add(pt);
      torchLights.push({
        light: pt,
        baseIntensity,
        phase: (node.gx * 3.1 + node.gz * 2.3 + idx * 1.9),
        baseX: pt.position.x,
        baseY: pt.position.y,
        baseZ: pt.position.z,
      });
    });
  }

  function addThresholdBridge(edge, bothBuilt) {
    // Sculpted stone threshold arch & stepped bridge uniting door-to-door chambers
    const g = new THREE.Group();
    const { mid, axis, from, to } = edge;
    g.position.set(mid.x, mid.y, mid.z);
    if (axis === 'x') g.rotation.y = Math.PI / 2;

    const span = 7.4;
    const width = 6.8;
    const isCisternLink = from.id === 'p002' || to.id === 'p002';
    const deckY = isCisternLink ? 1.85 : 0.72;

    // Flagstone threshold deck
    const deck = new THREE.Mesh(new THREE.BoxGeometry(width, 1.1, span), trimStoneMat);
    deck.position.y = deckY - 0.55;
    deck.castShadow = true;
    deck.receiveShadow = true;
    g.add(deck);

    // Sub-bridge supporting arch corbel
    const under = new THREE.Mesh(new THREE.BoxGeometry(width - 0.8, 3.6, span - 1.2), basaltMat);
    under.position.y = deckY - 2.6;
    g.add(under);

    // Stepped transition ramps if connecting to Sunken Cistern's elevated walkway
    if (isCisternLink) {
      const cisternIsPositiveZ = (axis === 'z' && to.id === 'p002') || (axis === 'x' && to.id === 'p002');
      const dir = cisternIsPositiveZ ? 1 : -1;
      for (let s = 0; s < 4; s++) {
        const step = new THREE.Mesh(new THREE.BoxGeometry(width - 1.2, 0.36, 1.35), trimStoneMat);
        step.position.set(0, 0.8 + s * 0.42, dir * (-2.2 + s * 1.45));
        step.receiveShadow = true;
        g.add(step);
      }
    }

    // Twin stone doorway piers + overhead Gothic threshold lintel
    const pierGeo = new THREE.BoxGeometry(1.15, 7.6, 2.2);
    for (const side of [-1, 1]) {
      const pier = new THREE.Mesh(pierGeo, trimStoneMat);
      pier.position.set(side * (width * 0.5 - 0.45), deckY + 3.6, 0);
      pier.castShadow = true;
      pier.receiveShadow = true;
      g.add(pier);

      // Low parapet curb
      const curb = new THREE.Mesh(new THREE.BoxGeometry(0.55, 1.05, span), trimStoneMat);
      curb.position.set(side * (width * 0.5 - 0.25), deckY + 0.52, 0);
      g.add(curb);

      // Iron wall brazier & glowing ember flame on each threshold pier
      const sconce = new THREE.Mesh(new THREE.CylinderGeometry(0.28, 0.16, 0.55, 6), ironMat);
      sconce.position.set(side * (width * 0.5 - 0.95), deckY + 3.4, 0);
      g.add(sconce);

      const flame = new THREE.Mesh(new THREE.OctahedronGeometry(0.24, 0), flameMat);
      flame.position.set(side * (width * 0.5 - 0.95), deckY + 3.82, 0);
      g.add(flame);
      torchFlames.push({ mesh: flame, phase: mid.x * 0.3 + mid.z * 0.5 + side });
    }

    // Pointed arch ribs overhead
    const archLeft = new THREE.Mesh(new THREE.BoxGeometry(3.8, 0.9, 1.9), trimStoneMat);
    archLeft.position.set(-1.5, deckY + 7.7, 0);
    archLeft.rotation.z = 0.36;
    g.add(archLeft);

    const archRight = new THREE.Mesh(new THREE.BoxGeometry(3.8, 0.9, 1.9), trimStoneMat);
    archRight.position.set(1.5, deckY + 7.7, 0);
    archRight.rotation.z = -0.36;
    g.add(archRight);

    const keystone = new THREE.Mesh(new THREE.BoxGeometry(1.1, 1.4, 2.1), ironMat);
    keystone.position.set(0, deckY + 8.35, 0);
    g.add(keystone);

    if (bothBuilt) {
      const bridgeTorch = new THREE.PointLight(0xff8c2b, 32, 24, 1.6);
      bridgeTorch.position.set(mid.x, mid.y + deckY + 4.2, mid.z);
      scene.add(bridgeTorch);
      torchLights.push({
        light: bridgeTorch,
        baseIntensity: 32,
        phase: mid.z * 0.17 + 0.8,
        baseX: bridgeTorch.position.x,
        baseY: bridgeTorch.position.y,
        baseZ: bridgeTorch.position.z,
      });
    }

    connectorsGroup.add(g);
  }

  function addWireframeConnector(edge) {
    const { from, to, type, mid } = edge;
    if (type === 'vertical') {
      // Glowing vertical lift/spiral shaft wireframe connecting Upper Keep or Deep Undercroft
      const h = Math.abs(to.y - from.y);
      const shaftGeo = new THREE.CylinderGeometry(3.2, 3.2, h, 8, 4, true);
      const edges = new THREE.EdgesGeometry(shaftGeo);
      const mat = new THREE.LineBasicMaterial({ color: 0xe6a147, transparent: true, opacity: 0.42 });
      const shaft = new THREE.LineSegments(edges, mat);
      shaft.position.set(mid.x, mid.y + 4, mid.z);
      connectorsGroup.add(shaft);
      return;
    }

    // Horizontal corridor rail & threshold portal frame between open chamber sockets
    const span = CELL_PITCH - CHAMBER_FOOTPRINT + 2.2;
    const isX = edge.axis === 'x';
    const box = new THREE.BoxGeometry(isX ? span : 5.4, 5.2, isX ? 5.4 : span);
    const edges = new THREE.EdgesGeometry(box);
    const mat = new THREE.LineBasicMaterial({ color: 0xb67b39, transparent: true, opacity: 0.34 });
    const corridor = new THREE.LineSegments(edges, mat);
    corridor.position.set(mid.x, mid.y + 2.6, mid.z);
    connectorsGroup.add(corridor);
  }

  function createOpenChamberSocket(item, node) {
    const group = new THREE.Group();
    group.position.set(node.x, node.y, node.z);

    const color = TIER_WIRE_COLORS[item.tier] ?? 0xe69f3a;
    const isSelected = item.id === selectedId;

    // Chamber volume wireframe
    const boxGeo = new THREE.BoxGeometry(CHAMBER_FOOTPRINT, CHAMBER_HEIGHT, CHAMBER_FOOTPRINT);
    const wireMat = new THREE.LineBasicMaterial({
      color,
      transparent: true,
      opacity: isSelected ? 0.92 : 0.36,
    });
    const wire = new THREE.LineSegments(new THREE.EdgesGeometry(boxGeo), wireMat);
    wire.position.y = CHAMBER_HEIGHT * 0.5;
    group.add(wire);

    // Glowing floor rune pad outline
    const floorMat = new THREE.MeshBasicMaterial({
      color,
      transparent: true,
      opacity: isSelected ? 0.2 : 0.06,
      side: THREE.DoubleSide,
      depthWrite: false,
    });
    const floorPad = new THREE.Mesh(new THREE.PlaneGeometry(CHAMBER_FOOTPRINT - 1.2, CHAMBER_FOOTPRINT - 1.2), floorMat);
    floorPad.rotation.x = -Math.PI / 2;
    floorPad.position.y = 0.12;
    group.add(floorPad);

    // Doorway portal arch outlines on every connected cardinal face
    const portalMat = new THREE.LineBasicMaterial({
      color: 0xffc670,
      transparent: true,
      opacity: isSelected ? 0.95 : 0.5,
    });
    const portalBox = new THREE.EdgesGeometry(new THREE.BoxGeometry(5.6, 6.2, 0.5));
    const half = CHAMBER_FOOTPRINT * 0.5;
    for (const dir of node.portals) {
      if (dir === 'UP' || dir === 'DOWN') continue;
      const arch = new THREE.LineSegments(portalBox, portalMat);
      if (dir === 'N') arch.position.set(0, 3.1, -half);
      if (dir === 'S') arch.position.set(0, 3.1, half);
      if (dir === 'E') { arch.position.set(half, 3.1, 0); arch.rotation.y = Math.PI / 2; }
      if (dir === 'W') { arch.position.set(-half, 3.1, 0); arch.rotation.y = Math.PI / 2; }
      group.add(arch);
    }

    // Invisible click hit volume
    const hit = new THREE.Mesh(
      new THREE.BoxGeometry(CHAMBER_FOOTPRINT, 8, CHAMBER_FOOTPRINT),
      new THREE.MeshBasicMaterial({ visible: false }),
    );
    hit.position.y = 4;
    hit.userData = { id: item.id, kind: 'open' };
    group.add(hit);
    pickTargets.push(hit);

    dungeonRoot.add(group);
    openWireframes.set(item.id, { group, wireMat, floorMat, portalMat, tier: item.tier });
  }

  // Camera & interaction state
  let mode = 'isometric'; // 'isometric' | 'orbit' | 'crawl'
  let lightingMode = 'torchlight'; // 'torchlight' | 'blueprint'
  let autoTour = false;
  let tourProgress = 0;
  let selectedId = null;

  const target = new THREE.Vector3(0, 5.5, 28);
  let sphRadius = 82;
  let sphTheta = -0.82;
  let sphPhi = 0.96;

  const crawlPos = new THREE.Vector3(0, 2.75, -13.5);
  let crawlYaw = 0; // looking along +Z (from Gatehouse -> Cistern -> Pendulums)
  let crawlPitch = 0.05;
  const keys = new Set();

  function syncCamera() {
    if (mode === 'crawl') {
      camera.position.copy(crawlPos);
      const look = new THREE.Vector3(
        crawlPos.x + Math.sin(crawlYaw) * Math.cos(crawlPitch) * 20,
        crawlPos.y + Math.sin(crawlPitch) * 20,
        crawlPos.z + Math.cos(crawlYaw) * Math.cos(crawlPitch) * 20,
      );
      camera.lookAt(look);
    } else {
      const sinP = Math.sin(sphPhi);
      camera.position.set(
        target.x + sphRadius * sinP * Math.sin(sphTheta),
        target.y + sphRadius * Math.cos(sphPhi),
        target.z + sphRadius * sinP * Math.cos(sphTheta),
      );
      camera.lookAt(target);
    }
  }

  function applyOrbitFromVectors(posArr, targetArr, fov) {
    target.set(...targetArr);
    const off = new THREE.Vector3(...posArr).sub(target);
    sphRadius = off.length();
    sphTheta = Math.atan2(off.x, off.z);
    sphPhi = Math.acos(THREE.MathUtils.clamp(off.y / sphRadius, -0.96, 0.96));
    if (fov && camera.fov !== fov) {
      camera.fov = fov;
      camera.updateProjectionMatrix();
    }
    syncCamera();
  }

  function setLightingMode(nextMode) {
    lightingMode = nextMode === 'blueprint' ? 'blueprint' : 'torchlight';
    const isBlueprint = lightingMode === 'blueprint';
    if (isBlueprint) {
      scene.background.setHex(0x1b2432);
      scene.fog = new THREE.FogExp2(0x1b2432, 0.0022);
      scene.environment = blueprintEnvRT.texture;
      hemi.color.setHex(0xd6e6ff);
      hemi.groundColor.setHex(0x4f5a6b);
      hemi.intensity = 1.45;
      ambient.color.setHex(0x9fb2cc);
      ambient.intensity = 0.72;
      moonRim.color.setHex(0xffffff);
      moonRim.intensity = 2.15;
      warmFill.color.setHex(0xfff0dd);
      warmFill.intensity = 1.15;
      abyssGlow.intensity = 18;
      embers.visible = false;
      renderer.toneMappingExposure = 1.28;
    } else {
      scene.background.setHex(0x0b0d12);
      scene.fog = new THREE.FogExp2(0x0b0d12, 0.0046);
      scene.environment = torchEnvRT.texture;
      hemi.color.setHex(0x526b94);
      hemi.groundColor.setHex(0x1a1410);
      hemi.intensity = 0.52;
      ambient.color.setHex(0x1f2533);
      ambient.intensity = 0.32;
      moonRim.color.setHex(0x9ec0f0);
      moonRim.intensity = 1.55;
      warmFill.color.setHex(0xffb46b);
      warmFill.intensity = 0.58;
      abyssGlow.intensity = 40;
      embers.visible = true;
      renderer.toneMappingExposure = 1.16;
    }

    const palette = isBlueprint ? TIER_BLUEPRINT_COLORS : TIER_WIRE_COLORS;
    for (const [id, entry] of openWireframes.entries()) {
      const col = palette[entry.tier] ?? palette.starter;
      entry.wireMat.color.setHex(col);
      entry.floorMat.color.setHex(col);
      entry.wireMat.opacity = id === selectedId ? 0.96 : (isBlueprint ? 0.58 : 0.36);
    }
  }

  function resize() {
    const w = Math.max(320, container.clientWidth);
    const h = Math.max(320, container.clientHeight);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    renderer.setSize(w, h, false);
  }

  function makePlate(item, node) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'maker-plate';
    btn.dataset.id = item.id;
    const titleSpan = document.createElement('span');
    titleSpan.className = 'plate-title';
    titleSpan.textContent = `${item.id.toUpperCase()} · ${item.part?.title ?? item.title}`;
    const makerSpan = document.createElement('span');
    makerSpan.className = 'plate-maker';
    makerSpan.textContent = `${node.wing} · ${item.builder ? `by ${item.builder}` : 'Built'}`;
    btn.append(titleSpan, makerSpan);
    btn.classList.toggle('is-selected', item.id === selectedId);
    btn.addEventListener('click', () => onSelect?.(item.id));
    plateLayer.appendChild(btn);
    return btn;
  }

  function selectItem(id) {
    selectedId = id;
    for (const [k, el] of plateEls.entries()) {
      el.classList.toggle('is-selected', k === id);
    }
    const isBlueprint = lightingMode === 'blueprint';
    for (const [k, wf] of openWireframes.entries()) {
      const sel = k === id;
      wf.wireMat.opacity = sel ? 0.96 : (isBlueprint ? 0.58 : 0.36);
      wf.floorMat.opacity = sel ? 0.24 : 0.06;
      wf.portalMat.opacity = sel ? 0.98 : 0.5;
    }
  }

  async function loadIndex(index) {
    const builtSet = new Set(index.items.filter((it) => it.built && it.part?.gltfUrl).map((it) => it.id));

    // Build all graph foundations & connectors
    for (const node of DUNGEON_NODES) {
      addSupportFoundation(node, builtSet.has(node.id));
    }
    for (const edge of chamberLinks()) {
      const aBuilt = builtSet.has(edge.a);
      const bBuilt = builtSet.has(edge.b);
      if (edge.type === 'horizontal' && (aBuilt && bBuilt)) {
        addThresholdBridge(edge, true);
      } else if (edge.type === 'horizontal' && (aBuilt || bBuilt)) {
        addThresholdBridge(edge, false);
        addWireframeConnector(edge);
      } else {
        addWireframeConnector(edge);
      }
    }

    // Load built PBR glTF chambers & create open socket wireframes
    const loads = [];
    for (const item of index.items) {
      const node = chamberNode(item.id);
      if (!node) continue;
      if (item.built && item.part?.gltfUrl) {
        loads.push(
          loadPartModel(item.part.gltfUrl)
            .then((model) => {
              model.position.set(node.x, node.y, node.z);
              model.userData = { id: item.id, kind: 'built' };
              model.traverse((obj) => {
                if (obj.isMesh) {
                  obj.userData = { id: item.id, kind: 'built' };
                  pickTargets.push(obj);
                }
              });
              dungeonRoot.add(model);
              const box = new THREE.Box3().setFromObject(model);
              const height = Math.max(12, box.max.y - node.y);
              builtGroups.set(item.id, { group: model, node, height });
              plateEls.set(item.id, makePlate(item, node));
              addChamberTorches(node);
            })
            .catch((err) => {
              console.error(`Failed loading ${item.id}:`, err);
            }),
        );
      } else {
        createOpenChamberSocket(item, node);
      }
    }
    await Promise.all(loads);
  }

  function setAutoTour(enabled) {
    autoTour = Boolean(enabled);
    if (autoTour) {
      mode = 'crawl';
      if (camera.fov !== 56) {
        camera.fov = 56;
        camera.updateProjectionMatrix();
      }
      onModeChange?.('crawl');
      onTourStatus?.(true, AUTO_TOUR_WAYPOINTS[0].label);
    } else {
      onTourStatus?.(false, '');
    }
  }

  function setMode(nextMode) {
    autoTour = false;
    onTourStatus?.(false, '');
    if (nextMode === 'crawl') {
      mode = 'crawl';
      camera.fov = 56;
      camera.updateProjectionMatrix();
      crawlPos.set(0, 2.75, -13.5);
      crawlYaw = 0;
      crawlPitch = 0.06;
      syncCamera();
    } else if (nextMode === 'isometric') {
      mode = 'isometric';
      const p = PRESETS.isometric;
      applyOrbitFromVectors(p.pos, p.target, p.fov);
    } else {
      mode = 'orbit';
      const p = PRESETS.orbit;
      applyOrbitFromVectors(p.pos, p.target, p.fov);
    }
    onModeChange?.(mode);
  }

  function focusPreset(name) {
    autoTour = false;
    onTourStatus?.(false, '');
    const p = PRESETS[name] ?? PRESETS.isometric;
    mode = p.mode === 'isometric' ? 'isometric' : 'orbit';
    applyOrbitFromVectors(p.pos, p.target, p.fov);
    onModeChange?.(mode);
  }

  function focusChamber(id) {
    const node = chamberNode(id);
    if (!node) return;
    autoTour = false;
    onTourStatus?.(false, '');
    if (mode === 'crawl') {
      crawlPos.set(node.x, node.y + node.walkY, node.z - 8.5);
      crawlYaw = 0;
      crawlPitch = 0.05;
      syncCamera();
      return;
    }
    const entry = builtGroups.get(id);
    const h = entry?.height ?? CHAMBER_HEIGHT;
    mode = 'orbit';
    if (camera.fov !== 44) {
      camera.fov = 44;
      camera.updateProjectionMatrix();
    }
    target.set(node.x, node.y + h * 0.42, node.z);
    sphRadius = Math.max(30, h * 2.15);
    sphPhi = 1.06;
    syncCamera();
    onModeChange?.(mode);
  }

  function setVisibleIds(visibleSet) {
    for (const [id, entry] of builtGroups.entries()) {
      const show = !visibleSet || visibleSet.has(id);
      entry.group.visible = show;
      const plate = plateEls.get(id);
      if (plate) plate.style.display = show ? '' : 'none';
    }
  }

  function stepWalk(forward, strafe) {
    if (autoTour) setAutoTour(false);
    if (mode !== 'crawl') setMode('crawl');
    const fwdX = Math.sin(crawlYaw);
    const fwdZ = Math.cos(crawlYaw);
    const rightX = -Math.cos(crawlYaw);
    const rightZ = Math.sin(crawlYaw);
    crawlPos.x = THREE.MathUtils.clamp(crawlPos.x + fwdX * forward + rightX * strafe, bounds.minX, bounds.maxX);
    crawlPos.z = THREE.MathUtils.clamp(crawlPos.z + fwdZ * forward + rightZ * strafe, bounds.minZ - 14, bounds.maxZ);
    const desiredY = crawlElevationAt(crawlPos.x, crawlPos.z);
    crawlPos.y = THREE.MathUtils.lerp(crawlPos.y, desiredY, 0.25);
    syncCamera();
  }

  // Pointer orbit / first-person look + raycast click picking
  let dragging = false;
  let moved = false;
  let lastX = 0;
  let lastY = 0;
  const raycaster = new THREE.Raycaster();
  const pointer = new THREE.Vector2();

  renderer.domElement.addEventListener('pointerdown', (e) => {
    dragging = true;
    moved = false;
    lastX = e.clientX;
    lastY = e.clientY;
    renderer.domElement.setPointerCapture(e.pointerId);
  });

  renderer.domElement.addEventListener('pointermove', (e) => {
    if (!dragging) return;
    const dx = e.clientX - lastX;
    const dy = e.clientY - lastY;
    if (Math.hypot(dx, dy) > 3) {
      moved = true;
      if (autoTour) setAutoTour(false);
    }
    lastX = e.clientX;
    lastY = e.clientY;
    if (mode === 'crawl') {
      crawlYaw -= dx * 0.0045;
      crawlPitch = THREE.MathUtils.clamp(crawlPitch - dy * 0.004, -0.65, 0.72);
    } else {
      sphTheta -= dx * 0.006;
      sphPhi = THREE.MathUtils.clamp(sphPhi - dy * 0.005, 0.16, Math.PI * 0.49);
    }
    syncCamera();
  });

  renderer.domElement.addEventListener('pointerup', (e) => {
    dragging = false;
    if (!moved) {
      const rect = renderer.domElement.getBoundingClientRect();
      pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(pickTargets, false);
      if (hits.length > 0 && hits[0].object.userData?.id) {
        onSelect?.(hits[0].object.userData.id);
      }
    }
  });

  renderer.domElement.addEventListener('wheel', (e) => {
    e.preventDefault();
    if (mode === 'crawl') {
      stepWalk(-Math.sign(e.deltaY) * 2.8, 0);
    } else {
      sphRadius = THREE.MathUtils.clamp(sphRadius * (1 + e.deltaY * 0.0012), 18, 280);
      syncCamera();
    }
  }, { passive: false });

  window.addEventListener('keydown', (e) => {
    if (e.target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)) return;
    keys.add(e.code);
  });
  window.addEventListener('keyup', (e) => keys.delete(e.code));
  window.addEventListener('resize', resize);

  // Live claimed-slot forging beacons (pulsing amber obelisks on active desk slots)
  const beaconGroups = new Map();
  const beaconPlates = new Map();
  const risingModels = [];
  const beaconRingMat = new THREE.MeshStandardMaterial({
    color: 0xffb347,
    emissive: 0xff7b1c,
    emissiveIntensity: 1.5,
    roughness: 0.3,
    metalness: 0.6,
  });

  function makeLiveBeacon(node) {
    const g = new THREE.Group();
    g.position.set(node.x, node.y, node.z);
    const ring = new THREE.Mesh(new THREE.TorusGeometry(4.5, 0.22, 8, 24), beaconRingMat);
    ring.rotation.x = Math.PI / 2;
    ring.position.y = 4.2;
    const crystal = new THREE.Mesh(new THREE.OctahedronGeometry(1.4, 0), beaconRingMat);
    crystal.position.y = 7.5;
    g.add(ring, crystal);
    g.userData = { ring, crystal, node };
    return g;
  }

  function setLiveConstruction(liveMap) {
    const active = liveMap instanceof Map ? liveMap : new Map();
    for (const [id, bg] of beaconGroups.entries()) {
      if (!active.has(id) || builtGroups.has(id)) {
        dungeonRoot.remove(bg);
        beaconGroups.delete(id);
        const pel = beaconPlates.get(id);
        if (pel) { pel.remove(); beaconPlates.delete(id); }
      }
    }
    for (const [id, info] of active.entries()) {
      if (builtGroups.has(id) || beaconGroups.has(id)) continue;
      const node = chamberNode(id);
      if (!node) continue;
      const bg = makeLiveBeacon(node);
      dungeonRoot.add(bg);
      beaconGroups.set(id, bg);
      const badge = document.createElement('div');
      badge.className = 'maker-plate is-live';
      const strong = document.createElement('span');
      strong.className = 'plate-title';
      strong.textContent = `${id.toUpperCase()} · Forging now`;
      const span = document.createElement('span');
      span.className = 'plate-maker';
      span.textContent = typeof info === 'string' ? info : (info?.handle || 'Builder active');
      badge.append(strong, span);
      plateLayer.appendChild(badge);
      beaconPlates.set(id, badge);
    }
  }

  async function installLivePiece(item) {
    if (!item || !item.id || builtGroups.has(item.id) || !item.part?.gltfUrl) return;
    const node = chamberNode(item.id);
    if (!node) return;
    try {
      const model = await loadPartModel(item.part.gltfUrl);
      model.position.set(node.x, node.y, node.z);
      model.scale.set(1, 0.04, 1);
      model.userData = { id: item.id, kind: 'built' };
      dungeonRoot.add(model);
      builtGroups.set(item.id, { group: model, node, height: CHAMBER_HEIGHT });
      plateEls.set(item.id, makePlate(item, node));
      addChamberTorches(node);
      risingModels.push({ model, progress: 0.04 });
      const bg = beaconGroups.get(item.id);
      if (bg) { dungeonRoot.remove(bg); beaconGroups.delete(item.id); }
      const bp = beaconPlates.get(item.id);
      if (bp) { bp.remove(); beaconPlates.delete(item.id); }
    } catch (err) {
      console.error('Live chamber install failed:', err);
    }
  }

  const proj = new THREE.Vector3();
  function updatePlates() {
    const w = renderer.domElement.clientWidth;
    const h = renderer.domElement.clientHeight;
    const showPlates = mode !== 'crawl';
    for (const [id, entry] of builtGroups.entries()) {
      const el = plateEls.get(id);
      if (!el) continue;
      if (!showPlates || !entry.group.visible) {
        el.style.opacity = '0';
        continue;
      }
      proj.set(entry.node.x, entry.node.y + entry.height + 2.2, entry.node.z).project(camera);
      if (proj.z > 1 || proj.z < -1) {
        el.style.opacity = '0';
        continue;
      }
      const x = (proj.x * 0.5 + 0.5) * w;
      const y = (-proj.y * 0.5 + 0.5) * h;
      el.style.opacity = '1';
      el.style.transform = `translate(-50%, -100%) translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
    }
    for (const [id, bg] of beaconGroups.entries()) {
      const el = beaconPlates.get(id);
      if (!el) continue;
      if (!showPlates) { el.style.opacity = '0'; continue; }
      const n = bg.userData.node;
      proj.set(n.x, n.y + 11, n.z).project(camera);
      if (proj.z > 1 || proj.z < -1) { el.style.opacity = '0'; continue; }
      const x = (proj.x * 0.5 + 0.5) * w;
      const y = (-proj.y * 0.5 + 0.5) * h;
      el.style.opacity = '1';
      el.style.transform = `translate(-50%, -100%) translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
    }
  }

  const tourPosVec = new THREE.Vector3();
  const tourLookVec = new THREE.Vector3();
  let lastTourLabel = '';

  function advanceAutoTour(dt) {
    const count = AUTO_TOUR_WAYPOINTS.length;
    tourProgress = (tourProgress + dt * 0.22) % count;
    const i0 = Math.floor(tourProgress);
    const i1 = (i0 + 1) % count;
    const t = tourProgress - i0;
    const smooth = t * t * (3 - 2 * t);
    const w0 = AUTO_TOUR_WAYPOINTS[i0];
    const w1 = AUTO_TOUR_WAYPOINTS[i1];

    tourPosVec.set(...w0.pos).lerp(new THREE.Vector3(...w1.pos), smooth);
    tourLookVec.set(...w0.look).lerp(new THREE.Vector3(...w1.look), smooth);
    crawlPos.copy(tourPosVec);

    const dir = tourLookVec.clone().sub(tourPosVec).normalize();
    crawlYaw = Math.atan2(dir.x, dir.z);
    crawlPitch = Math.asin(THREE.MathUtils.clamp(dir.y, -0.7, 0.7));
    camera.position.copy(tourPosVec);
    camera.lookAt(tourLookVec);

    if (w0.label !== lastTourLabel) {
      lastTourLabel = w0.label;
      onTourStatus?.(true, w0.label);
    }
  }

  let raf = 0;
  let lastTime = performance.now();

  function tick(now) {
    const dt = Math.min(0.05, (now - lastTime) * 0.001);
    lastTime = now;
    const sec = now * 0.001;

    if (autoTour) {
      advanceAutoTour(dt);
    } else if (mode === 'crawl') {
      const spd = 12.5 * dt;
      if (keys.has('KeyW') || keys.has('ArrowUp')) stepWalk(spd, 0);
      if (keys.has('KeyS') || keys.has('ArrowDown')) stepWalk(-spd, 0);
      if (keys.has('KeyA') || keys.has('ArrowLeft')) stepWalk(0, -spd);
      if (keys.has('KeyD') || keys.has('ArrowRight')) stepWalk(0, spd);
    }

    // Organic torchlight flicker & flame dance
    const torchMult = lightingMode === 'blueprint' ? 0.35 : 1.0;
    for (const t of torchLights) {
      const flick = 1 + 0.13 * Math.sin(sec * 7.3 + t.phase) + 0.07 * Math.sin(sec * 15.1 + t.phase * 1.7);
      t.light.intensity = t.baseIntensity * flick * torchMult;
      t.light.position.y = t.baseY + Math.sin(sec * 9.2 + t.phase) * 0.08;
    }
    for (const f of torchFlames) {
      const s = 0.88 + 0.22 * Math.sin(sec * 11.4 + f.phase);
      f.mesh.scale.set(0.9, s * 1.25, 0.9);
    }

    // Rising abyssal ember motes
    if (embers.visible) {
      const posAttr = emberGeo.getAttribute('position');
      for (let i = 0; i < emberCount; i++) {
        let y = posAttr.getY(i) + emberSpeeds[i];
        if (y > 32) y = -16;
        posAttr.setY(i, y);
      }
      posAttr.needsUpdate = true;
    }

    // Animated live forging beacons
    for (const bg of beaconGroups.values()) {
      bg.userData.ring.rotation.z = sec * 0.8;
      bg.userData.crystal.rotation.y = sec * 1.4;
      bg.userData.crystal.position.y = 7.5 + Math.sin(sec * 2.5) * 0.6;
    }

    for (let i = risingModels.length - 1; i >= 0; i--) {
      const r = risingModels[i];
      r.progress = Math.min(1, r.progress + 0.035);
      r.model.scale.set(1, r.progress, 1);
      if (r.progress >= 1) risingModels.splice(i, 1);
    }

    renderer.render(scene, camera);
    updatePlates();
    raf = requestAnimationFrame(tick);
  }

  resize();
  focusPreset('isometric');
  raf = requestAnimationFrame(tick);

  return {
    loadIndex,
    focusPreset,
    focusChamber,
    focusPlot: focusChamber,
    setMode,
    setAutoTour,
    setLightingMode,
    setVisibleIds,
    selectItem,
    stepWalk,
    setLiveConstruction,
    installLivePiece,
    dispose() {
      cancelAnimationFrame(raf);
      torchEnvRT.dispose();
      blueprintEnvRT.dispose();
      renderer.dispose();
    },
  };
}

export const createCityViewer = createDungeonViewer;
