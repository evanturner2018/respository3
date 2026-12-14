// The 3D view: renderer, lighting (PBR settings close to Unreal's default look), grid, camera, framing.
import * as THREE from "three";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";

export function createViewport(canvas) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.localClippingEnabled = true; // crop preview

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x15181e);
  const pmrem = new THREE.PMREMGenerator(renderer);
  const room = new RoomEnvironment();
  scene.environment = pmrem.fromScene(room, 0.04).texture;
  scene.environmentIntensity = 0.9;
  room.traverse((o) => { o.geometry?.dispose(); o.material?.dispose(); });
  pmrem.dispose();

  const sun = new THREE.DirectionalLight(0xffffff, 1.6);
  sun.position.set(4, 8, 5);
  scene.add(sun, new THREE.GridHelper(20, 40, 0x3a414d, 0x262b34)); // 0.5 m cells

  const camera = new THREE.PerspectiveCamera(45, 1, 0.05, 500);
  camera.position.set(6, 5, 8);

  const resize = () => {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  };
  new ResizeObserver(resize).observe(canvas);
  resize();

  return {
    renderer, scene, camera,

    /** Renders every frame; `beforeRender` runs first (orbit damping). */
    start(beforeRender) {
      renderer.setAnimationLoop(() => { beforeRender?.(); renderer.render(scene, camera); });
    },

    /** Points the camera at `target` (an object) from the current viewing direction, so it fills the view. */
    frame(controls, target, minRadius = 1) {
      const box = new THREE.Box3().setFromObject(target);
      if (box.isEmpty()) box.set(new THREE.Vector3(-1, 0, -1), new THREE.Vector3(1, 1.5, 1));
      const center = box.getCenter(new THREE.Vector3());
      const radius = Math.max(box.getSize(new THREE.Vector3()).length() / 2, minRadius);
      const vfov = THREE.MathUtils.degToRad(camera.fov);
      const hfov = 2 * Math.atan(Math.tan(vfov / 2) * camera.aspect);
      const dist = (radius / Math.sin(Math.min(vfov, hfov) / 2)) * 1.05;
      camera.near = Math.max(0.005, dist / 200);
      camera.updateProjectionMatrix();
      const dir = camera.position.clone().sub(controls.target).normalize();
      controls.target.copy(center);
      camera.position.copy(center).addScaledVector(dir, dist);
      controls.update();
    },
  };
}
