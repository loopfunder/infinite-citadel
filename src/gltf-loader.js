// Full PBR glTF 2.0 loader for Infinite Citadel using vendored Three.js GLTFLoader.
// Decodes embedded base64 textures (albedo, normal, roughness/metalness, emissive) and shadows.
import * as THREE from '../vendor/three.mjs';

const gltfLoader = new THREE.GLTFLoader();

function configureScene(scene) {
  scene.traverse((obj) => {
    if (!obj.isMesh) return;
    obj.castShadow = true;
    obj.receiveShadow = true;
    const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
    for (const mat of mats) {
      if (!mat) continue;
      if (mat.isMeshStandardMaterial) {
        mat.envMapIntensity = 1.15;
        if (mat.emissive && (mat.emissive.r > 0.05 || mat.emissive.g > 0.05 || mat.emissive.b > 0.05)) {
          mat.emissiveIntensity = Math.max(mat.emissiveIntensity ?? 1, 1.8);
        }
        mat.needsUpdate = true;
      }
    }
  });
  return scene;
}

export function parseEmbeddedGltf(jsonText, resourcePath = '') {
  const payload = typeof jsonText === 'string' ? jsonText : JSON.stringify(jsonText);
  return new Promise((resolve, reject) => {
    gltfLoader.parse(
      payload,
      resourcePath,
      (gltf) => resolve(configureScene(gltf.scene)),
      (err) => reject(err instanceof Error ? err : new Error(String(err))),
    );
  });
}

export function parseGlb(arrayBuffer, resourcePath = '') {
  return new Promise((resolve, reject) => {
    gltfLoader.parse(
      arrayBuffer,
      resourcePath,
      (gltf) => resolve(configureScene(gltf.scene)),
      (err) => reject(err instanceof Error ? err : new Error(String(err))),
    );
  });
}

export async function loadPartModel(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`HTTP ${res.status} for ${url}`);
  const basePath = url.slice(0, url.lastIndexOf('/') + 1);
  if (url.toLowerCase().endsWith('.glb')) {
    return parseGlb(await res.arrayBuffer(), basePath);
  }
  return parseEmbeddedGltf(await res.text(), basePath);
}
