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
  return finish();
}
