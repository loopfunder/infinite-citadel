import * as THREE from '../vendor/three.mjs';

// Batch repeated details by material and geometry. Dimensions and pivots are in metres.
function atelier() {
  const root = new THREE.Group();
  const batches = new Map();
  const transform = new THREE.Object3D();
  const cube = new THREE.BoxGeometry();
  function place(material, x, y, z, w, h, d, yaw = 0, roll = 0, geometry = cube, pitch = 0) {
    if (!batches.has(material)) batches.set(material, new Map());
    const shapes = batches.get(material);
    if (!shapes.has(geometry)) shapes.set(geometry, []);
    transform.position.set(x, y, z);
    transform.rotation.set(pitch, yaw, roll, 'YXZ');
    transform.scale.set(w, h, d);
    transform.updateMatrix();
    shapes.get(geometry).push(transform.matrix.clone());
  }
  function finish() {
    for (const [mat, shapes] of batches) {
      for (const [geo, matrices] of shapes) {
        const batch = new THREE.InstancedMesh(geo, mat, matrices.length);
        matrices.forEach((matrix, index) => batch.setMatrixAt(index, matrix));
        batch.receiveShadow = !mat.isMeshBasicMaterial;
        batch.castShadow = !!mat.userData.casts;
        root.add(batch);
      }
    }
    return root;
  }
  const surface = (color, metalness = 0.06, roughness = 0.68, casts = false) =>
    new THREE.MeshStandardMaterial({ color, metalness, roughness, userData: { casts } });
  const luminous = (color) => new THREE.MeshBasicMaterial({ color, toneMapped: false });
  return { root, place, finish, surface, luminous };
}

// Picking uses individual hitboxes, including transparent proxies. Three's raycaster
// does not skip children of a hidden parent when handed a flat list.
export function canPick(mesh) {
  for (let parent = mesh.parent; parent; parent = parent.parent) {
    if (!parent.visible) return false;
  }
  return true;
}

export function buildScenery() {
  const { place, finish, surface, luminous } = atelier();
  const basalt = surface(0x2c3042);
  const iron = surface(0x546076, 0.62, 0.38);
  const deep = luminous(0x291822);
  const coal = luminous(0x662536);
  const molten = luminous(0xe2572f);
  const cracks = luminous(0xffbe68);
  const column = new THREE.CylinderGeometry(0.5, 0.54, 1, 6);
  // A staggered field of cooling hexagonal basalt, split by a winding river of light.
  place(deep, 0, -51, 40, 460, 1, 420);
  for (let row = -19; row <= 30; row++) {
    const z = row * 5.1;
    for (let col = -22; col <= 22; col++) {
      const x = (col + 0.5 * (row & 1)) * 5.89;
      const distance = Math.abs(x - 14 - 22 * Math.sin(z * 0.076) - 7 * Math.sin(z * 0.19));
      const y = -48 + Math.min(21, distance * 0.28) * (1 + 0.14 * Math.sin(row * 71 + col * 9));
      const mat = distance < 5 ? molten : distance < 12 ? coal : basalt;
      place(mat, x, (y - 58) * 0.5, z, 6.73, 58 + y, 6.73, 0, 0, column);
      if (distance < 10) place(cracks, x, y + 0.07, z, 0.14, 0.1, 4, col * 0.6);
    }
  }
  for (let i = -4; i <= 4; i++) {
    for (const side of [-1, 1]) {
      const x = i * 22,
        z = side * 98 + 32;
      place(iron, x, -36, z, 6, 27, 6, 0, 0, column);
      place(molten, x, -24, z, 6.23, 0.42, 6.23, 0, 0, column);
    }
  }
  // Lava spills out of the vents below the lowest playable tier.
  const falls = luminous(0xff5f21);
  falls.name = 'firefalls';
  const glow = spill(0xff4b12, 0.68);
  const screen = new THREE.PlaneGeometry();
  for (let i = -4; i <= 4; i++)
    for (const side of [-1, 1]) {
      const x = i * 22,
        z = side * 98 + 32;
      for (let j = -3; j <= 3; j++) {
        const h = 17 + 5 * Math.sin(j * 7 + i);
        place(j % 3 ? falls : cracks, x + j * 0.37, -24 - h / 2, z - side * 3.13, 0.39, h, 0.4);
      }
      place(glow, x, -27.5, z - side * 3.6, 18, 16, 1, 0, 0, screen);
    }
  return finish();
}

// Soft falloff cards are instanced along with the fixtures. No full-frame postprocessing.
function spill(color, opacity) {
  const mat = new THREE.MeshBasicMaterial({
    color,
    transparent: true,
    opacity,
    side: THREE.DoubleSide,
    depthWrite: false,
    toneMapped: false,
  });
  if (typeof document === 'undefined') return mat;
  const c = document.createElement('canvas');
  c.width = c.height = 96;
  const ctx = c.getContext('2d');
  const falloff = ctx.createRadialGradient(48, 48, 0, 48, 48, 48);
  falloff.addColorStop(0, 'white');
  falloff.addColorStop(0.18, 'rgba(255,255,255,.58)');
  falloff.addColorStop(0.5, 'rgba(255,255,255,.18)');
  falloff.addColorStop(1, 'rgba(255,255,255,0)');
  ctx.fillStyle = falloff;
  ctx.fillRect(0, 0, 96, 96);
  mat.map = new THREE.CanvasTexture(c);
  return mat;
}

// The sluices attach to the foundation, beneath the doors and walkable surface.
// One shared model for all occupied main-floor cells.
export function sluices() {
  const { place, finish, surface, luminous } = atelier();
  const trim = surface(0x636275, 0.35, 0.58);
  const soot = surface(0x1a1925);
  const core = luminous(0xffb33f);
  const lava = luminous(0xef4116);
  const radiance = spill(0xff560f, 0.68);
  const pane = new THREE.PlaneGeometry();
  for (let k = 0; k < 4; k++) {
    const a = (k * Math.PI) / 2;
    const face = (mat, x, y, z, w, h, d, shape) =>
      place(
        mat,
        x * Math.cos(a) + z * Math.sin(a),
        y,
        z * Math.cos(a) - x * Math.sin(a),
        w,
        h,
        d,
        a,
        0,
        shape,
      );
    face(soot, 0, -2, 11.2, 6, 2, 3.6);
    face(trim, 0, -3.1, 11.2, 6.8, 0.42, 3.78);
    face(trim, 0, -1, 11.2, 7, 0.39, 3.78);
    for (const side of [-1, 1]) {
      for (let j = 0; j < 5; j++) {
        face(trim, side * 9.5, -3 - j * 6, 9.5, 3.64, 1.04, 3.64);
        face(lava, side * 9.5, -2.34 - j * 6, 9.5, 3.27, 0.32, 3.27);
      }
    }
    for (let j = -5; j <= 5; j++) {
      const h = 38 + 6 * Math.cos(j * 12.94 + k * 5);
      face(lava, j * 0.32, -1.68 - h * 0.5, 13.07, 0.34, h, 0.49);
      for (let l = 0; l < 5; l++) {
        const size = 1.5 + 4 * Math.sin(j + l * 3.74) ** 2;
        face(core, j * 0.32, -6 - l * 7 - 1.4 * Math.sin(j * 4.12 + l), 13.35, 0.11, size, 0.13);
      }
    }
    face(radiance, 0, -11, 13.48, 22, 43, 1, pane);
    face(radiance, 0, -2, 13.5, 10, 8, 1, pane);
  }
  const model = finish();
  return {
    model,
    update(t) {
      const pulse = 0.5 + 0.37 * Math.sin(3.2 * t) + 0.13 * Math.sin(7.6 * t);
      radiance.opacity = 0.5 + 0.29 * pulse;
      lava.color.g = 0.048 + 0.08 * pulse;
    },
  };
}
