// three.js renderer for Shishpal. Loaded with dynamic import() only on devices
// and connections that qualify for 3D, so three.js never ships to the others.
import {
  WebGLRenderer, Scene, PerspectiveCamera, HemisphereLight, DirectionalLight, Mesh, PlaneGeometry,
  ShadowMaterial, PMREMGenerator, Box3, Vector3, Group, PCFSoftShadowMap, NeutralToneMapping, SRGBColorSpace,
} from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { LADDER, Governor } from './governor.js';

// Yaw (radians) that turns the GLB's front toward the camera; verified visually.
const MODEL_YAW = 0;
const HOP_MS = 750;

export class ShishpalRenderer {
  /**
   * @param {ArrayBuffer} buffer  GLB bytes (kept by the caller so the model is never downloaded twice)
   * @param {{level:number, ceiling:number, reducedMotion:boolean, mobile:boolean, onLevel?:Function}} opts
   */
  static async create(buffer, opts) {
    const r = new ShishpalRenderer(opts);
    await r.init(buffer);
    return r;
  }

  constructor({ level, ceiling, reducedMotion, mobile, software, onLevel }) {
    this.reducedMotion = reducedMotion;
    this.onLevel = onLevel;
    this.governor = new Governor({ level, ceiling });
    this.level = level;
    this.visible = false;
    this.pageVisible = !document.hidden;
    this.raf = 0;
    this.hopStart = -1;
    this.lastRender = 0;
    this.needsRender = true;
    this.host = null;

    this.canvas = document.createElement('canvas');
    this.canvas.className = 'shishpal-canvas';
    this.canvas.setAttribute('aria-hidden', 'true');
    this.renderer = new WebGLRenderer({
      canvas: this.canvas, alpha: true, antialias: !software,   // the canvas is small, so MSAA is cheap
      powerPreference: mobile ? 'low-power' : level === 0 ? 'high-performance' : 'default',
    });
    this.renderer.outputColorSpace = SRGBColorSpace;
    // Neutral tone mapping keeps the texture's base colors close to the original artwork.
    this.renderer.toneMapping = NeutralToneMapping;
    this.renderer.shadowMap.type = PCFSoftShadowMap;
    this.renderer.setClearColor(0x000000, 0);

    this.lost = false;
    this.canvas.addEventListener('webglcontextlost', e => { e.preventDefault(); if (this.disposed) return; this.lost = true; this.stop(); this.onContextLost?.(); });

    this.tick = this.tick.bind(this);
    this.onVisibility = () => { this.pageVisible = !document.hidden; this.update(); };
    document.addEventListener('visibilitychange', this.onVisibility);
  }

  async init(buffer) {
    const scene = this.scene = new Scene();
    const pmrem = new PMREMGenerator(this.renderer);
    // The material is metallic; without an environment map it would render dark.
    this.envTarget = pmrem.fromScene(new RoomEnvironment(), 0.04);
    pmrem.dispose();
    scene.environment = this.envTarget.texture;

    this.hemi = new HemisphereLight(0xf6f3ea, 0x8fa883, 0.9);
    this.key = new DirectionalLight(0xfffaf0, 1.6);
    this.key.position.set(0.5, 3, 1.6);
    this.key.shadow.mapSize.set(1024, 1024);
    this.key.shadow.radius = 6;
    this.key.shadow.bias = -0.0008;
    this.fill = new DirectionalLight(0xe6eedc, 0.5);
    this.fill.position.set(-2, 0.6, 1.5);
    scene.add(this.hemi, this.key, this.fill, this.key.target);

    const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);
    const gltf = await loader.parseAsync(buffer, '');
    const model = gltf.scene;
    model.rotation.y = MODEL_YAW;
    model.traverse(o => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = false; } });

    // Center the character: feet on y=0, centered on x/z.
    const box = new Box3().setFromObject(model);
    const size = box.getSize(new Vector3()), center = box.getCenter(new Vector3());
    model.position.set(-center.x, -box.min.y, -center.z);
    this.size = size;
    this.rig = new Group();      // animated (bob / sway / hop)
    this.rig.add(model);
    scene.add(this.rig);

    this.ground = new Mesh(new PlaneGeometry(size.x * 3, size.z * 3), new ShadowMaterial({ opacity: 0.16 }));
    this.ground.rotation.x = -Math.PI / 2;
    this.ground.receiveShadow = true;
    scene.add(this.ground);
    this.key.target.position.set(0, size.y * 0.4, 0);
    const s = Math.max(size.x, size.z) * 1.2;
    Object.assign(this.key.shadow.camera, { left: -s, right: s, top: s, bottom: -s, near: 0.1, far: 10 });

    this.camera = new PerspectiveCamera(22, 1, 0.01, 50);
    this.applyLevel(this.level, false);
  }

  /** Move the persistent canvas into a freshly rendered host element. */
  attach(host) {
    if (this.host === host) return;
    this.host = host;
    host.appendChild(this.canvas);
    this.ro?.disconnect();
    this.ro = new ResizeObserver(() => this.resize());
    this.ro.observe(host);
    this.resize();
  }
  detach() {
    this.ro?.disconnect(); this.ro = null;
    this.canvas.remove();
    this.host = null;
    this.setVisible(false);
  }

  setVisible(v) { this.visible = v; this.update(); }

  resize() {
    if (!this.host) return;
    const w = this.host.clientWidth, h = this.host.clientHeight;
    if (!w || !h) return;
    this.renderer.setPixelRatio(this.pixelRatio());
    this.renderer.setSize(w, h, false);
    this.frame(w / h);
    this.invalidate();
  }

  pixelRatio() { return Math.min(window.devicePixelRatio || 1, LADDER[this.level].pixelRatio); }

  /** Fit the whole character (plus hop headroom) into the viewport. */
  frame(aspect) {
    const { x, y, z } = this.size;
    const cam = this.camera;
    cam.aspect = aspect;
    const height = y * 1.14;                 // headroom above the head for the hop
    const width = Math.max(x, z) * 1.06;
    const vFov = cam.fov * Math.PI / 180;
    const distV = height / 2 / Math.tan(vFov / 2);
    const distH = width / 2 / (Math.tan(vFov / 2) * aspect);
    const dist = Math.max(distV, distH) + z / 2;
    const cy = height / 2 - y * 0.03;
    cam.position.set(0, cy + dist * 0.06, dist);
    cam.lookAt(0, cy, 0);
    cam.updateProjectionMatrix();
  }

  applyLevel(level, notify = true) {
    this.level = level;
    const q = LADDER[level];
    this.renderer.shadowMap.enabled = q.shadows;
    this.key.castShadow = q.shadows;
    this.ground.visible = q.shadows;
    this.key.visible = q.lights !== 'minimal';
    this.fill.visible = q.lights === 'full';
    this.hemi.intensity = q.lights === 'minimal' ? 1.4 : 0.9;
    this.scene.environmentIntensity = q.lights === 'minimal' ? 0.9 : 0.75;
    this.scene.traverse(o => { if (o.material) o.material.needsUpdate = true; });
    this.resize();
    this.invalidate();
    if (notify) this.onLevel?.(q);
  }

  /** Should the loop be running right now? */
  animating() {
    if (this.lost || !this.visible || !this.pageVisible || !this.host) return false;
    if (this.hopStart >= 0) return true;
    return !this.reducedMotion && LADDER[this.level].idle !== 'none';
  }

  update() {
    if (this.lost) return;
    if (this.animating()) this.start();
    else { this.stop(); if (this.needsRender && this.visible && this.pageVisible && this.host) this.render(performance.now()); }
  }
  start() { if (!this.raf) { this.governor.pause(); this.raf = requestAnimationFrame(this.tick); } }
  stop() { if (this.raf) cancelAnimationFrame(this.raf); this.raf = 0; this.governor.pause(); }
  invalidate() { this.needsRender = true; if (!this.raf) this.update(); }

  hop() {
    if (this.reducedMotion) return;
    this.hopStart = performance.now();
    this.update();
  }

  tick(now) {
    this.raf = requestAnimationFrame(this.tick);
    // The governor samples requestAnimationFrame cadence, so capped levels still reveal headroom.
    const change = this.governor.frame(now);
    if (change) this.applyLevel(change.level);
    const cap = LADDER[this.level].fpsCap;
    if (cap && now - this.lastRender < 1000 / cap - 2) return;
    this.render(now);
    if (!this.animating()) this.stop();
  }

  render(now) {
    const q = LADDER[this.level], rig = this.rig, h = this.size.y;
    rig.position.set(0, 0, 0); rig.rotation.set(0, 0, 0); rig.scale.setScalar(1);
    if (!this.reducedMotion) {
      const t = now / 1000;
      if (q.idle !== 'none') rig.position.y = (Math.sin(t * Math.PI * 2 / 4.5) * 0.5 + 0.5) * h * 0.03;
      if (q.idle === 'full') {
        rig.rotation.y = Math.sin(t * Math.PI * 2 / 7) * 0.14;
        rig.scale.y = 1 + Math.sin(t * Math.PI * 2 / 3.2) * 0.006;
      }
      if (this.hopStart >= 0) {
        const p = (now - this.hopStart) / HOP_MS;
        if (p >= 1) this.hopStart = -1;
        else {
          // Same rhythm as the CSS sp-hop keyframes in the design.
          rig.position.y += Math.sin(Math.PI * Math.min(1, p / 0.8)) * h * 0.13;
          rig.rotation.z = Math.sin(p * Math.PI * 3) * 0.08 * (1 - p);
        }
      }
    }
    this.renderer.render(this.scene, this.camera);
    this.lastRender = now;
    this.needsRender = false;
  }

  stats() {
    const info = this.renderer.info;
    return { level: LADDER[this.level].name, pixelRatio: this.renderer.getPixelRatio(), fps: this.governor.lastFps ?? null, running: !!this.raf, visible: this.visible, pageVisible: this.pageVisible, attached: !!this.host, triangles: info.render.triangles, geometries: info.memory.geometries, textures: info.memory.textures };
  }

  /** Free every GPU resource. The caller keeps the GLB bytes for instant re-creation. */
  dispose() {
    this.disposed = true;
    this.onContextLost = null;
    this.stop();
    document.removeEventListener('visibilitychange', this.onVisibility);
    this.detach();
    this.scene?.traverse(o => {
      o.geometry?.dispose();
      const mats = o.material ? [].concat(o.material) : [];
      mats.forEach(m => { Object.values(m).forEach(v => { if (v?.isTexture) { v.source?.data?.close?.(); v.dispose(); } }); m.dispose(); });
    });
    this.envTarget?.dispose();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
    this.scene = null;
  }
}
