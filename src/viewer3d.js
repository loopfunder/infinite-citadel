// Interactive Three.js 3D viewer for Infinite Citadel.
// Renders an interlocking torchlit 3D roguelike dungeon megastructure suspended over an abyssal cavern.
// Supports Orbit, Isometric, Overview, first-person Dungeon Crawl with Auto-Tour, Torchlight/Blueprint lighting,
// PMREM metallic/wet-stone reflections, flickering chamber torchlights, and clickable chamber inspection.
import { buildScenery, canPick, sluices } from './scenery.js';
import * as THREE from '../vendor/three.mjs';
import { disposeModel, loadPartModel } from './gltf-loader.js';
import { createLightPool } from './light-pool.js';
import { PieceStreamer, fitOrbitToPoints, fogDensityForDistance, framingScale, profileFromEnvironment } from './piece-budget.js';
import { createPlateOverlay } from './plate-layout.js';
import {
  AUTO_TOUR_WAYPOINTS,
  CELL_PITCH,
  CHAMBER_FOOTPRINT,
  CHAMBER_HEIGHT,
  DUNGEON_NODES,
  chamberLinks,
  chamberNode,
  THRESHOLD,
  dungeonBounds,
  exteriorLightScale,
  thresholdDeckTop,
  tourEyeFloor,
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

// The isometric and orbit presets were composed for the three-chamber entry spine; they are re-fitted
// to whatever is built.
const FITTED_PRESETS = new Set(['isometric', 'orbit']);
const MAX_FIT_DISTANCE = 300;
const TORCH_FOG = 0.0046;
const BLUEPRINT_FOG = 0.0022;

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
  scene.add(buildScenery());
  scene.background = new THREE.Color(0x142239);
  scene.fog = new THREE.FogExp2(0x142239, TORCH_FOG);

  const camera = new THREE.PerspectiveCamera(36, 16 / 9, 0.35, 1200);
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
  // Device caps: pixel ratio, shadow map, texture size and how many chambers may be resident at once.
  const profile = profileFromEnvironment(window);
  renderer.setPixelRatio(profile.pixelRatio);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.16;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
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
  moonRim.shadow.mapSize.set(profile.shadowMapSize, profile.shadowMapSize);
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

  const abyssGlow = new THREE.PointLight(0xff5e27, 180, 220, 1.6);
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
  const plans = new THREE.Group();
  plans.visible = false;
  dungeonRoot.add(plans);
  const connectorsGroup = new THREE.Group();
  dungeonRoot.add(connectorsGroup);

  const builtGroups = new Map();
  const openWireframes = new Map();
  const plateEls = new Map();
  const pickTargets = [];
  // Torch positions for every built chamber and bridge; a fixed pool of real lights follows the camera.
  const torchDefs = [];
  const torchPoolGroup = new THREE.Group();
  scene.add(torchPoolGroup);
  const torchPool = createLightPool(torchPoolGroup, profile.maxPointLights);
  const torchFlames = [];
  const thresholdEdges = []; // threshold bridges in the scene, for the auto-tour head room
  const bounds = dungeonBounds();

  const forge = sluices();
  const vents = [];
  const stillForge = window.matchMedia('(prefers-reduced-motion: reduce)');
  function addSupportFoundation(node, isBuilt) {
    const g = new THREE.Group();
    g.position.set(node.x, node.y, node.z);
    if (isBuilt) {
      if (node.level === 0) {
        const vent = forge.model.clone();
        vents.push(vent);
        g.add(vent);
      }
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
      plans.add(g);
      g.add(col);
      return;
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
      torchDefs.push({
        x: node.x + lx,
        y: node.y + ly,
        z: node.z + lz,
        color: 0xff9238,
        intensity: baseIntensity,
        distance,
        decay: 1.5,
        phase: (node.gx * 3.1 + node.gz * 2.3 + idx * 1.9),
        // The central chamber torch matters more than the two corner ones when lights are scarce.
        priority: idx === 0 ? 1.6 : 1,
      });
    });
  }

  function addThresholdBridge(edge, bothBuilt) {
    // Sculpted stone threshold arch & stepped bridge uniting door-to-door chambers
    const g = new THREE.Group();
    const { mid, axis, from, to } = edge;
    g.position.set(mid.x, mid.y, mid.z);
    if (axis === 'x') g.rotation.y = Math.PI / 2;

    const span = THRESHOLD.span;
    const width = THRESHOLD.width;
    const isCisternLink = from.id === 'p002' || to.id === 'p002';
    const deckY = thresholdDeckTop(edge) - mid.y;
    thresholdEdges.push(edge);

    // Flagstone threshold deck. A link into the Sunken Cistern climbs to its raised walkway, so its
    // deck is a ramp (level with the lower chamber's floor at one end) rather than a waist-high block
    // standing in that chamber's doorway.
    const cistern = from.id === 'p002' ? from : to;
    // +1 when the cistern end is local +z (the group is turned a quarter for links along x).
    const cisternDir = isCisternLink ? Math.sign(axis === 'x' ? cistern.x - mid.x : cistern.z - mid.z) : 0;
    const tilt = isCisternLink ? Math.atan2(THRESHOLD.cisternRampRise, span) : 0;
    const deck = new THREE.Mesh(new THREE.BoxGeometry(width, 1.1, span / Math.cos(tilt)), trimStoneMat);
    deck.position.y = deckY - 0.55;
    deck.rotation.x = -cisternDir * tilt;
    deck.castShadow = true;
    deck.receiveShadow = true;
    g.add(deck);

    // Sub-bridge supporting arch corbel
    const under = new THREE.Mesh(new THREE.BoxGeometry(width - 0.8, 3.6, span - 1.2), basaltMat);
    under.position.y = deckY - 2.6;
    g.add(under);

    // Twin stone doorway piers + overhead Gothic threshold lintel
    const pierGeo = new THREE.BoxGeometry(1.15, 7.6, 2.2);
    for (const side of [-1, 1]) {
      const pier = new THREE.Mesh(pierGeo, trimStoneMat);
      pier.position.set(side * (width * 0.5 - 0.45), deckY + 3.6, 0);
      pier.castShadow = true;
      pier.receiveShadow = true;
      g.add(pier);

      // Low parapet curb
      const curb = new THREE.Mesh(new THREE.BoxGeometry(0.55, THRESHOLD.curbHeight, span / Math.cos(tilt)), trimStoneMat);
      curb.position.set(side * (width * 0.5 - 0.25), deckY + THRESHOLD.curbHeight * 0.5, 0);
      curb.rotation.x = -cisternDir * tilt;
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
      torchDefs.push({
        x: mid.x,
        y: mid.y + deckY + 4.2,
        z: mid.z,
        color: 0xff8c2b,
        intensity: 32,
        distance: 24,
        decay: 1.6,
        phase: mid.z * 0.17 + 0.8,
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
      plans.add(shaft);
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
    plans.add(corridor);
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
    group.visible = isSelected || lightingMode === 'blueprint';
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

  const lightBase = { hemi: 0.52, ambient: 0.32, moonRim: 1.55, warmFill: 0.58 };
  let fogBase = TORCH_FOG;
  let exposureBase = 1.16;
  let activePreset = null; // name of the fitted preset still in effect, cleared once the visitor moves the camera
  let streamDirty = true;
  let streamClock = 0;

  // The torchlit fog and exposure are tuned for standing among the chambers. From the pulled-back
  // exterior views the same fog swallows the structure, so thin it and lift exposure with distance.
  // The exterior views also lift the sky fill and moon key (see exteriorLightScale); the blueprint
  // rig is already bright, so it takes only a little of that.
  function updateAtmosphere() {
    const inside = mode === 'crawl';
    const raw = exteriorLightScale(inside ? 0 : sphRadius);
    const k = lightingMode === 'blueprint' ? 0.25 : 1;
    const fill = 1 + (raw.fill - 1) * k;
    const key = 1 + (raw.key - 1) * k;
    hemi.intensity = lightBase.hemi * fill;
    ambient.intensity = lightBase.ambient * fill;
    moonRim.intensity = lightBase.moonRim * key;
    warmFill.intensity = lightBase.warmFill * key;
    if (inside) {
      scene.fog.density = fogBase;
      renderer.toneMappingExposure = exposureBase;
      return;
    }
    scene.fog.density = fogDensityForDistance(fogBase, sphRadius * 1.2);
    renderer.toneMappingExposure = exposureBase * (1 + (raw.exposure - 1) * (lightingMode === 'blueprint' ? 0.5 : 1));
  }

  function lightFocus() {
    return mode === 'crawl' ? { x: crawlPos.x, y: crawlPos.y, z: crawlPos.z } : { x: target.x, y: target.y, z: target.z };
  }

  // Where the camera is, plus where it is heading, so chambers are resident before they come into view.
  function streamFocus() {
    if (mode !== 'crawl') return [{ x: target.x, y: target.y, z: target.z }];
    const points = [
      { x: crawlPos.x, y: crawlPos.y, z: crawlPos.z },
      {
        x: crawlPos.x + Math.sin(crawlYaw) * CELL_PITCH,
        y: crawlPos.y,
        z: crawlPos.z + Math.cos(crawlYaw) * CELL_PITCH,
      },
    ];
    if (autoTour) {
      const next = AUTO_TOUR_WAYPOINTS[(Math.floor(tourProgress) + 1) % AUTO_TOUR_WAYPOINTS.length];
      points.push({ x: next.pos[0], y: next.pos[1], z: next.pos[2] });
    }
    return points;
  }

  function refreshTorches() {
    torchPool.setDefs(torchDefs, lightFocus());
  }

  // Bounds of the chambers that are actually built, for framing the exterior presets.
  function builtExtent() {
    let minX = Infinity; let maxX = -Infinity; let minZ = Infinity; let maxZ = -Infinity;
    for (const entry of builtGroups.values()) {
      if (entry.node.level !== 0) continue;
      minX = Math.min(minX, entry.node.x); maxX = Math.max(maxX, entry.node.x);
      minZ = Math.min(minZ, entry.node.z); maxZ = Math.max(maxZ, entry.node.z);
    }
    if (!Number.isFinite(minX)) return null;
    const half = CHAMBER_FOOTPRINT * 0.5;
    const rx = (maxX - minX) * 0.5 + half;
    const rz = (maxZ - minZ) * 0.5 + half;
    return {
      x: (minX + maxX) * 0.5,
      z: (minZ + maxZ) * 0.5,
      radius: Math.hypot(rx, rz, CHAMBER_HEIGHT * 0.5),
    };
  }

  function builtCorners() {
    const half = CHAMBER_FOOTPRINT * 0.5;
    const pts = [];
    for (const entry of builtGroups.values()) {
      const { x, y, z } = entry.node;
      const top = y + (entry.height ?? CHAMBER_HEIGHT);
      for (const dx of [-half, half]) for (const dz of [-half, half]) for (const yy of [y, top]) pts.push({ x: x + dx, y: yy, z: z + dz });
    }
    return pts;
  }

  function applyPreset(name) {
    const p = PRESETS[name] ?? PRESETS.isometric;
    let pos = p.pos;
    let tgt = p.target;
    let scale = framingScale(camera.aspect);
    const extent = FITTED_PRESETS.has(name) ? builtExtent() : null;
    if (extent) {
      // Keep the composed viewing direction, then frame the corners of every built chamber exactly
      // (so a phone held upright shows the whole cluster, centred, instead of cropping its ends).
      const off = new THREE.Vector3(p.pos[0] - p.target[0], p.pos[1] - p.target[1], p.pos[2] - p.target[2]);
      const composed = off.length();
      off.normalize();
      const fit = fitOrbitToPoints({
        points: builtCorners(),
        target: { x: extent.x, y: p.target[1], z: extent.z },
        dir: off,
        fovDeg: p.fov,
        aspect: camera.aspect,
      });
      tgt = [fit.target.x, fit.target.y, fit.target.z];
      pos = [tgt[0] + off.x * composed, tgt[1] + off.y * composed, tgt[2] + off.z * composed];
      // Past a point a tiny, fogged megastructure is worse than a cropped one.
      scale = Math.max(0.75, Math.min(fit.distance, MAX_FIT_DISTANCE) / composed);
    }
    applyOrbitFromVectors(pos, tgt, p.fov, scale);
    activePreset = FITTED_PRESETS.has(name) ? name : null;
  }

  function syncCamera() {
    streamDirty = true;
    updateAtmosphere();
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

  function applyOrbitFromVectors(posArr, targetArr, fov, scale = 1) {
    target.set(...targetArr);
    const off = new THREE.Vector3(...posArr).sub(target);
    const len = off.length();
    sphRadius = len * scale;
    sphTheta = Math.atan2(off.x, off.z);
    sphPhi = Math.acos(THREE.MathUtils.clamp(off.y / len, -0.96, 0.96));
    if (fov && camera.fov !== fov) {
      camera.fov = fov;
      camera.updateProjectionMatrix();
    }
    syncCamera();
  }

  function setLightingMode(nextMode) {
    lightingMode = nextMode === 'blueprint' ? 'blueprint' : 'torchlight';
    const isBlueprint = lightingMode === 'blueprint';
    for (const vent of vents) vent.visible = !isBlueprint;
    if (isBlueprint) {
      scene.background.setHex(0x1b2432);
      scene.fog = new THREE.FogExp2(0x1b2432, BLUEPRINT_FOG);
      fogBase = BLUEPRINT_FOG;
      exposureBase = 1.28;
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
      Object.assign(lightBase, { hemi: 1.45, ambient: 0.72, moonRim: 2.15, warmFill: 1.15 });
      abyssGlow.intensity = 18;
      embers.visible = false;
      renderer.toneMappingExposure = 1.28;
    } else {
      scene.background.setHex(0x142239);
      scene.fog = new THREE.FogExp2(0x142239, TORCH_FOG);
      fogBase = TORCH_FOG;
      exposureBase = 1.16;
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
      Object.assign(lightBase, { hemi: 0.52, ambient: 0.32, moonRim: 1.55, warmFill: 0.58 });
      abyssGlow.intensity = 180;
      embers.visible = true;
      renderer.toneMappingExposure = 1.16;
    }

    plans.visible = isBlueprint;
    const palette = isBlueprint ? TIER_BLUEPRINT_COLORS : TIER_WIRE_COLORS;
    for (const [id, entry] of openWireframes.entries()) {
      const col = palette[entry.tier] ?? palette.starter;
      entry.group.visible = isBlueprint || id === selectedId;
      entry.wireMat.color.setHex(col);
      entry.floorMat.color.setHex(col);
      entry.wireMat.opacity = id === selectedId ? 0.96 : (isBlueprint ? 0.58 : 0.36);
    }
    updateAtmosphere();
  }

  function resize() {
    const w = Math.max(320, container.clientWidth);
    const h = Math.max(320, container.clientHeight);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    renderer.setSize(w, h, false);
    // A fitted preset depends on the aspect ratio, so re-fit it while the visitor has not moved the camera.
    if (activePreset && mode !== 'crawl') applyPreset(activePreset);
  }

  function makePlate(item, node) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'maker-plate';
    btn.dataset.id = item.id;
    btn.dataset.short = item.id.toUpperCase();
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

  // Stand-in for a built chamber whose model is not resident: a dark block with a warm outline, so
  // the megastructure still reads as built from the exterior views.
  const proxyGeo = new THREE.BoxGeometry(CHAMBER_FOOTPRINT - 0.6, CHAMBER_HEIGHT, CHAMBER_FOOTPRINT - 0.6);
  const proxyEdgeGeo = new THREE.EdgesGeometry(proxyGeo);
  // Unlit on purpose: it costs nothing per light and never needs a shader rebuild.
  const proxyMat = new THREE.MeshBasicMaterial({ color: 0x1d2129, side: THREE.DoubleSide });
  const proxyEdgeMat = new THREE.LineBasicMaterial({ color: 0xb88a4c, transparent: true, opacity: 0.7 });

  function makeProxy(id) {
    const block = new THREE.Mesh(proxyGeo, proxyMat);
    block.position.y = CHAMBER_HEIGHT * 0.5;
    block.userData = { id, kind: 'built' };
    block.add(new THREE.LineSegments(proxyEdgeGeo, proxyEdgeMat));
    return block;
  }

  function removePickTargets(list) {
    if (!list.length) return;
    const drop = new Set(list);
    for (let i = pickTargets.length - 1; i >= 0; i--) {
      if (drop.has(pickTargets[i])) pickTargets.splice(i, 1);
    }
  }

  async function loadPiece(id) {
    const entry = builtGroups.get(id);
    if (!entry) throw new Error(`unknown piece ${id}`);
    const model = await loadPartModel(entry.url, {
      maxTextureSize: profile.maxTextureSize,
      maxAnisotropy: Math.min(profile.maxAnisotropy, renderer.capabilities.getMaxAnisotropy()),
      decodeConcurrency: profile.maxConcurrentDecodes,
    });
    if (entry.model) unloadPiece(id);
    model.userData = { ...model.userData, id, kind: 'built' };
    const meshes = [];
    model.traverse((obj) => {
      if (obj.isMesh) {
        obj.userData = { id, kind: 'built' };
        meshes.push(obj);
      }
    });
    entry.group.add(model);
    entry.model = model;
    entry.meshes = meshes;
    entry.proxy.visible = false;
    removePickTargets([entry.proxy]);
    pickTargets.push(...meshes);
    const box = new THREE.Box3().setFromObject(model);
    if (Number.isFinite(box.max.y)) entry.height = Math.max(12, (box.max.y - entry.node.y) / Math.max(0.04, entry.group.scale.y));
    return { bytes: model.userData.gpu?.bytes };
  }

  function unloadPiece(id) {
    const entry = builtGroups.get(id);
    if (!entry || !entry.model) return;
    removePickTargets(entry.meshes);
    disposeModel(entry.model);
    entry.model = null;
    entry.meshes = [];
    entry.proxy.visible = true;
    if (!pickTargets.includes(entry.proxy)) pickTargets.push(entry.proxy);
  }

  const streamer = new PieceStreamer({
    profile,
    load: loadPiece,
    unload: unloadPiece,
    onError: (id, err) => console.error(`Failed loading ${id}:`, err),
  });

  function registerBuilt(item, node) {
    const group = new THREE.Group();
    group.position.set(node.x, node.y, node.z);
    group.userData = { id: item.id, kind: 'built' };
    const proxy = makeProxy(item.id);
    group.add(proxy);
    dungeonRoot.add(group);
    pickTargets.push(proxy);
    builtGroups.set(item.id, {
      group,
      proxy,
      model: null,
      meshes: [],
      url: item.part.gltfUrl,
      node,
      height: CHAMBER_HEIGHT,
    });
    plateEls.set(item.id, makePlate(item, node));
    addChamberTorches(node);
    streamer.add(item.id, { x: node.x, y: node.y + 4, z: node.z });
  }

  function selectItem(id) {
    selectedId = id;
    for (const [k, el] of plateEls.entries()) {
      el.classList.toggle('is-selected', k === id);
    }
    const isBlueprint = lightingMode === 'blueprint';
    for (const [k, wf] of openWireframes.entries()) {
      const sel = k === id;
      wf.group.visible = isBlueprint || sel;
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

    // Register built chambers (stand-ins first) & create open socket wireframes
    for (const item of index.items) {
      const node = chamberNode(item.id);
      if (!node) continue;
      if (item.built && item.part?.gltfUrl) {
        registerBuilt(item, node);
      } else {
        createOpenChamberSocket(item, node);
      }
    }
    refreshTorches();
    // Re-frame the opening view around what is built, unless the visitor has already moved the camera.
    if (activePreset && mode !== 'crawl') applyPreset(activePreset);
    // Bring in the chambers around the camera (nearest first, within the device budget) before returning.
    streamer.update(streamFocus());
    await streamer.whenIdle();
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
      activePreset = null;
      updateAtmosphere();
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
      activePreset = null;
      syncCamera();
    } else if (nextMode === 'isometric') {
      mode = 'isometric';
      applyPreset('isometric');
    } else {
      mode = 'orbit';
      applyPreset('orbit');
    }
    onModeChange?.(mode);
  }

  function focusPreset(name) {
    autoTour = false;
    onTourStatus?.(false, '');
    const p = PRESETS[name] ?? PRESETS.isometric;
    mode = p.mode === 'isometric' ? 'isometric' : 'orbit';
    applyPreset(PRESETS[name] ? name : 'isometric');
    onModeChange?.(mode);
  }

  function focusChamber(id) {
    const node = chamberNode(id);
    if (!node) return;
    autoTour = false;
    onTourStatus?.(false, '');
    activePreset = null;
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
    sphRadius = Math.max(30, h * 2.15) * framingScale(camera.aspect);
    sphPhi = 1.06;
    syncCamera();
    onModeChange?.(mode);
  }

  // Build replay: pieces not yet built at the scrubbed moment are hidden and give their GPU memory
  // back; scrubbing forward again streams them back in.
  function setVisibleIds(visibleSet) {
    for (const [id, entry] of builtGroups.entries()) {
      const show = !visibleSet || visibleSet.has(id);
      entry.group.visible = show;
      streamer.setHidden(id, !show);
      const plate = plateEls.get(id);
      if (plate) plate.style.display = show ? '' : 'none';
    }
    streamer.update(streamFocus());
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
      activePreset = null;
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
      const hits = raycaster.intersectObjects(pickTargets.filter(canPick), false);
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
      activePreset = null;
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
      badge.dataset.short = id.toUpperCase();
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
    registerBuilt(item, node);
    const entry = builtGroups.get(item.id);
    entry.group.scale.set(1, 0.04, 1);
    risingModels.push({ model: entry.group, progress: 0.04 });
    const bg = beaconGroups.get(item.id);
    if (bg) { dungeonRoot.remove(bg); beaconGroups.delete(item.id); }
    const bp = beaconPlates.get(item.id);
    if (bp) { bp.remove(); beaconPlates.delete(item.id); }
    refreshTorches();
    streamDirty = true;
  }

  const proj = new THREE.Vector3();
  const plateOverlay = createPlateOverlay();
  const plateItems = [];
  function pushPlate(id, el, x, y, z) {
    proj.set(x, y, z);
    const depth = camera.position.distanceTo(proj);
    proj.project(camera);
    plateItems.push({
      id,
      el,
      x: (proj.x * 0.5 + 0.5) * plateW,
      y: (-proj.y * 0.5 + 0.5) * plateH,
      depth,
      behind: proj.z > 1 || proj.z < -1,
    });
  }
  let plateW = 0;
  let plateH = 0;
  // Plates are laid out together each frame: the selected and nearest ones in full, nudged apart
  // and kept inside the canvas, the rest collapsed to their id or hidden (see plate-layout.js).
  function updatePlates() {
    plateW = renderer.domElement.clientWidth;
    plateH = renderer.domElement.clientHeight;
    const showPlates = mode !== 'crawl';
    plateItems.length = 0;
    for (const [id, entry] of builtGroups.entries()) {
      const el = plateEls.get(id);
      if (!el) continue;
      if (!showPlates || !entry.group.visible || (lightingMode !== 'blueprint' && selectedId !== id)) {
        plateOverlay.hide(el);
        continue;
      }
      pushPlate(id, el, entry.node.x, entry.node.y + entry.height + 2.2, entry.node.z);
    }
    for (const [id, bg] of beaconGroups.entries()) {
      const el = beaconPlates.get(id);
      if (!el) continue;
      if (!showPlates) {
        plateOverlay.hide(el);
        continue;
      }
      const n = bg.userData.node;
      pushPlate(`live:${id}`, el, n.x, n.y + 11, n.z);
    }
    plateOverlay.apply(plateItems, { width: plateW, height: plateH, selectedId });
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
    // Rise over the threshold decks and curbs instead of skimming them at knee height.
    const eyeFloor = tourEyeFloor(tourPosVec.x, tourPosVec.z, thresholdEdges);
    if (tourPosVec.y < eyeFloor) {
      const lift = eyeFloor - tourPosVec.y;
      tourPosVec.y += lift;
      tourLookVec.y += lift * 0.8;
    }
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
    if (!stillForge.matches && lightingMode === 'torchlight') forge.update(sec);
    const torchMult = lightingMode === 'blueprint' ? 0.35 : 1.0;
    torchPool.step(dt);
    for (const slot of torchPool.slots) {
      const t = slot.def;
      if (!t) continue;
      const flick = 1 + 0.13 * Math.sin(sec * 7.3 + t.phase) + 0.07 * Math.sin(sec * 15.1 + t.phase * 1.7);
      slot.light.intensity = t.intensity * flick * torchMult * slot.fade;
      slot.light.position.y = t.y + Math.sin(sec * 9.2 + t.phase) * 0.08;
    }

    // Re-plan which chambers and torches are resident a few times a second, sooner after a camera move.
    streamClock += dt;
    if (streamClock > 0.25 && (streamDirty || autoTour || streamClock > 1)) {
      streamClock = 0;
      streamDirty = false;
      streamer.update(streamFocus());
      torchPool.update(lightFocus());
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

  function getStats() {
    return {
      tier: profile.tier,
      pixelRatio: renderer.getPixelRatio(),
      shadowMapSize: profile.shadowMapSize,
      maxTextureSize: profile.maxTextureSize,
      pointLights: torchPool.size + 1,
      lightPositions: torchPool.defCount + 1,
      pieces: streamer.stats(),
      render: { ...renderer.info.render },
      memory: { ...renderer.info.memory },
    };
  }
  window.__viewerStats = getStats;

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
    getStats,
    dispose() {
      cancelAnimationFrame(raf);
      for (const id of builtGroups.keys()) unloadPiece(id);
      proxyGeo.dispose();
      proxyEdgeGeo.dispose();
      proxyMat.dispose();
      proxyEdgeMat.dispose();
      torchEnvRT.dispose();
      blueprintEnvRT.dispose();
      renderer.dispose();
    },
  };
}

export const createCityViewer = createDungeonViewer;
