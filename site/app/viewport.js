// The 3D view: renderer, lighting (PBR settings close to Unreal's default look), grid, camera, framing.
import * as THREE from "three";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";

/** A dark box with glowing panels (pink, cyan, amber, warm windows) standing in for a neon-lit street. */
function neonStreet() {
  const env = new THREE.Scene();
  env.add(new THREE.Mesh(new THREE.BoxGeometry(20, 12, 20), new THREE.MeshBasicMaterial({ color: 0x06070c, side: THREE.BackSide })));
  const panels = [
    [0xff2a8a, 6, [-9.5, 3, -2], [0.2, 3, 5]], [0x18d8ff, 6, [9.5, 2, 3], [0.2, 2, 6]],
    [0xffa020, 4, [3, 1.5, -9.5], [5, 1.2, 0.2]], [0xffc890, 3, [-4, 4, 9.5], [6, 2, 0.2]],
    [0x6070ff, 1.5, [0, 5.9, 0], [14, 0.2, 14]], [0xff2a8a, 4, [6, 4.5, -9.5], [2, 3, 0.2]],
  ];
  for (const [color, k, pos, size] of panels) {
    const m = new THREE.Mesh(new THREE.BoxGeometry(...size), new THREE.MeshBasicMaterial({ color: new THREE.Color(color).multiplyScalar(k) }));
    m.position.set(...pos);
    env.add(m);
  }
  return env;
}

export function createViewport(canvas) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.localClippingEnabled = true; // crop preview

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x15181e);
  // Reflection/ambient environments: a neutral studio for day, and a dark street ringed with neon panels
  // for night, so glossy and chrome looks pick up coloured reflections.
  const pmrem = new THREE.PMREMGenerator(renderer);
  const bake = (env) => {
    const tex = pmrem.fromScene(env, 0.04).texture;
    env.traverse((o) => { o.geometry?.dispose(); o.material?.dispose(); });
    return tex;
  };
  const envs = { day: bake(new RoomEnvironment()), night: bake(neonStreet()) };
  pmrem.dispose();
  scene.environment = envs.day;
  scene.environmentIntensity = 0.9;

  const sun = new THREE.DirectionalLight(0xffffff, 1.6);
  sun.position.set(4, 8, 5);
  const grid = new THREE.GridHelper(20, 40, 0x3a414d, 0x262b34); // 0.5 m cells
  grid.position.y = -0.01; // just under y = 0, so a floor or road laid there hides it instead of flickering with it
  const sky = new THREE.HemisphereLight(0x5a6fb0, 0x3a1430, 0); // night fill: city-glow blue above, magenta bounce below
  scene.add(sun, sky, grid);

  // Day shows true colours; night is dark enough for neon and lit windows to carry the scene.
  const LIGHTING = {
    day:   { bg: 0x15181e, env: 0.9, sun: 1.6, sunColor: 0xffffff, sky: 0, grid: 1 },
    night: { bg: 0x07080f, env: 0.55, sun: 0.15, sunColor: 0x8fa2ff, sky: 0.9, grid: 0.35 },
  };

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

    setLighting(mode) {
      const l = LIGHTING[mode] || LIGHTING.day;
      scene.environment = envs[mode] || envs.day;
      scene.background.set(l.bg);
      scene.environmentIntensity = l.env;
      sun.intensity = l.sun;
      sun.color.set(l.sunColor);
      sky.intensity = l.sky;
      grid.material.opacity = l.grid;
      grid.material.transparent = l.grid < 1;
    },

    /** Renders every frame; `beforeRender` runs first (orbit damping). */
    start(beforeRender) {
      renderer.setAnimationLoop(() => { beforeRender?.(); renderer.render(scene, camera); });
    },

    /** Points the camera at `target` (an object, or a list of them) from the current viewing direction, so it fills the view. */
    frame(controls, target, minRadius = 1) {
      const box = new THREE.Box3();
      for (const o of [target].flat()) box.expandByObject(o);
      if (box.isEmpty()) box.set(new THREE.Vector3(-1, 0, -1), new THREE.Vector3(1, 1.5, 1));
      const center = box.getCenter(new THREE.Vector3());
      const radius = Math.max(box.getSize(new THREE.Vector3()).length() / 2, minRadius);
      const vfov = THREE.MathUtils.degToRad(camera.fov);
      const hfov = 2 * Math.atan(Math.tan(vfov / 2) * camera.aspect);
      const dist = (radius / Math.sin(Math.min(vfov, hfov) / 2)) * 1.05;
      camera.near = Math.max(0.005, dist / 200);
      camera.far = Math.max(500, (dist + radius) * 1.5); // a place as big as a city block stays whole
      camera.updateProjectionMatrix();
      const dir = camera.position.clone().sub(controls.target).normalize();
      controls.target.copy(center);
      camera.position.copy(center).addScaledVector(dir, dist);
      controls.update();
    },
  };
}
