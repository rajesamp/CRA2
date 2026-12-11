/* A trefoil drawn as a grid of swept circles. The opaque front faces hide
   the wires of any strand passing behind them. */
(() => {
  "use strict";

  const TAU = Math.PI * 2;
  const RINGS = 144;
  const SIDES = 24;

  function makeTube() {
    const nodes = [];
    const faces = [];

    for (let ring = 0; ring < RINGS; ring++) {
      const t = TAU * ring / RINGS;
      const c = Math.cos(2 * t), s = Math.sin(2 * t);
      const wave = Math.cos(3 * t), rise = Math.sin(3 * t);
      const radius = 1.84 + 0.89 * wave;
      const x = radius * c, y = radius * s, z = 1.13 * rise;
      const dx = -2.67 * rise * c - 2 * radius * s;
      const dy = -2.67 * rise * s + 2 * radius * c;
      const dz = 3.39 * wave;
      const length = Math.hypot(dx, dy, dz);
      const tx = dx / length, ty = dy / length, tz = dz / length;

      // Project the outward radial direction onto the cross-section plane.
      const dot = c * tx + s * ty;
      const n = Math.hypot(c - dot * tx, s - dot * ty, dot * tz);
      const nx = (c - dot * tx) / n, ny = (s - dot * ty) / n, nz = -dot * tz / n;
      const bx = ty * nz - tz * ny, by = tz * nx - tx * nz, bz = tx * ny - ty * nx;

      for (let side = 0; side < SIDES; side++) {
        const a = TAU * side / SIDES;
        const u = Math.cos(a), v = Math.sin(a);
        const i = nx * u + bx * v, j = ny * u + by * v, k = nz * u + bz * v;
        nodes.push({x: x + 0.47 * i, y: y + 0.47 * j, z: z + 0.47 * k, i, j, k});
      }
    }

    const at = (ring, side) => nodes[(ring % RINGS) * SIDES + (side % SIDES)];
    for (let ring = 0; ring < RINGS; ring++) {
      for (let side = 0; side < SIDES; side++) {
        const a = at(ring, side), b = at(ring + 1, side);
        const c = at(ring + 1, side + 1), d = at(ring, side + 1);
        faces.push({
          a, b, c, d, ring, side,
          nx: (a.i + b.i + c.i + d.i) / 4,
          ny: (a.j + b.j + c.j + d.j) / 4,
          nz: (a.k + b.k + c.k + d.k) / 4,
        });
      }
    }
    return {nodes, faces};
  }

  function palette(from, to) {
    return Array.from({length: 64}, (_, index) => {
      const rgb = from.map((channel, i) => Math.round(channel + (to[i] - channel) * index / 63));
      return `rgb(${rgb.join(",")})`;
    });
  }

  function start() {
    const canvas = document.getElementById("signal-canvas");
    const context = canvas && canvas.getContext("2d");
    if (!context) return;
    const motion = document.getElementById("signal-motion");
    const buildSurface = canvas.closest(".signal-surface");
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    const {nodes, faces} = makeTube();
    const visibleFaces = [];
    const surface = palette([20, 11, 8], [97, 37, 14]);
    const rings = palette([106, 43, 17], [255, 217, 153]);
    const strands = palette([72, 30, 14], [255, 145, 66]);
    let width = 0, height = 0;
    let yaw = -0.40, pitch = 0.58, elapsed = 0;
    let inView = false, enabled = true, frame = 0, lastTime = 0;
    let drag = null;
    let buildProgress = null, drawnProgress = null;

    function draw() {
      if (!width || !height) return;
      context.clearRect(0, 0, width, height);
      drawnProgress = buildProgress;
      canvas.dataset.ready = "true";
      if (buildProgress === 0) return;
      const assembling = buildProgress !== null && buildProgress < 1;
      let minX = Infinity, maxX = -Infinity;
      const cy = Math.cos(yaw + Math.sin(elapsed * 0.11) * 0.33);
      const sy = Math.sin(yaw + Math.sin(elapsed * 0.11) * 0.33);
      const cx = Math.cos(pitch + Math.sin(elapsed * 0.08) * 0.16);
      const sx = Math.sin(pitch + Math.sin(elapsed * 0.08) * 0.16);
      const roll = -0.27 + Math.sin(elapsed * 0.075) * 0.16;
      const cr = Math.cos(roll), sr = Math.sin(roll);
      const scale = Math.min(width / 6.55, height / 6.4) * 0.97;
      for (const node of nodes) {
        const x = cy * node.x + sy * node.z;
        const z = -sy * node.x + cy * node.z;
        const y = cx * node.y - sx * z;
        node.depth = sx * node.y + cx * z;
        node.px = width / 2 + (cr * x - sr * y) * scale;
        node.py = height / 2 - (sr * x + cr * y) * scale;
        if (assembling) {
          minX = Math.min(minX, node.px);
          maxX = Math.max(maxX, node.px);
        }
      }

      const span = assembling ? maxX - minX : 0;
      const edge = assembling ? minX + buildProgress * span : Infinity;
      visibleFaces.length = 0;
      for (const face of faces) {
        const nx = cy * face.nx + sy * face.nz;
        const z = -sy * face.nx + cy * face.nz;
        const ny = cx * face.ny - sx * z;
        const nz = sx * face.ny + cx * z;
        if (nz < -0.015) continue;
        // Sparse construction ribs precede the copper surface at the tool head.
        const x = (face.a.px + face.b.px + face.c.px + face.d.px) / 4;
        face.ghost = x > edge;
        face.seam = assembling && !face.ghost && x > edge - span * 0.022;
        if (face.ghost && (x > edge + span * 0.16 || (face.ring % 5 !== 0 && face.side % 6 !== 0))) continue;
        face.depth = (face.a.depth + face.b.depth + face.c.depth + face.d.depth) / 4;
        const light = Math.max(0, -0.38 * nx + 0.55 * ny + 0.72 * nz);
        const highlight = Math.pow(Math.max(0, -0.29 * nx + 0.38 * ny + 0.88 * nz), 9);
        const tone = 0.08 + 0.72 * light + 0.32 * highlight + 0.06 * face.depth + 0.13 * (1 - nz);
        face.tone = Math.max(0, Math.min(63, Math.round(tone * 63)));
        visibleFaces.push(face);
      }
      visibleFaces.sort((a, b) => a.depth - b.depth);
      const weight = Math.max(0.66, Math.min(1.15, scale / 60));
      context.lineJoin = "round";
      for (const {a, b, c, d, tone, ghost, seam, ring, side} of visibleFaces) {
        if (ghost) {
          context.beginPath();
          if (ring % 5 === 0) {
            context.moveTo(a.px, a.py);
            context.lineTo(d.px, d.py);
          }
          if (side % 6 === 0) {
            context.moveTo(a.px, a.py);
            context.lineTo(b.px, b.py);
          }
          context.strokeStyle = "rgba(250, 176, 107, .58)";
          context.lineWidth = weight;
          context.stroke();
          continue;
        }
        context.beginPath();
        context.moveTo(a.px, a.py);
        context.lineTo(b.px, b.py);
        context.lineTo(c.px, c.py);
        context.lineTo(d.px, d.py);
        context.closePath();
        context.fillStyle = surface[tone];
        context.fill();
        context.strokeStyle = strands[tone];
        context.lineWidth = weight * 0.82;
        context.stroke();
        context.beginPath();
        context.moveTo(a.px, a.py);
        context.lineTo(d.px, d.py);
        context.strokeStyle = seam ? "#ffe6bf" : rings[tone];
        context.lineWidth = weight * 1.35;
        context.stroke();
      }
    }

    function animate(time) {
      frame = window.requestAnimationFrame(animate);
      if (time - lastTime < 1000 / 30) return;
      elapsed += lastTime ? Math.min((time - lastTime) / 1000, 0.1) : 0;
      lastTime = time;
      draw();
    }

    function syncMotion() {
      const building = buildProgress !== null;
      const allowed = enabled && !reducedMotion.matches && !building;
      if (motion) {
        motion.setAttribute("aria-pressed", String(allowed));
        motion.disabled = reducedMotion.matches || building;
        const label = building ? "Rotation paused during assembly" : reducedMotion.matches ? "Motion paused for reduced motion" :
          (allowed ? "Pause rotation" : "Play rotation");
        motion.setAttribute("aria-label", label);
        motion.title = label;
      }
      if (allowed && inView && !document.hidden && !drag) {
        if (!frame) frame = window.requestAnimationFrame(animate);
      } else {
        window.cancelAnimationFrame(frame);
        frame = 0;
        lastTime = 0;
      }
    }

    function syncBuild() {
      const phase = buildSurface.dataset.buildState;
      const wasBuilding = buildProgress !== null;
      if (phase === "working") {
        const fill = Number.parseFloat(buildSurface.style.getPropertyValue("--build-fill")) || 0;
        buildProgress = Math.min(1, Math.max(0, fill / 100));
      } else {
        buildProgress = phase === "queued" ? 0 : phase === "done" ? 1 : null;
      }
      // During assembly the tour clock alone advances the canvas, including pause/replay.
      if (wasBuilding !== (buildProgress !== null)) {
        drag = null;
        syncMotion();
      }
      if (drawnProgress !== buildProgress &&
          (buildProgress === null || drawnProgress === null || buildProgress === 0 ||
           buildProgress === 1 || Math.abs(drawnProgress - buildProgress) >= 0.005)) draw();
    }

    function resize() {
      const rect = canvas.getBoundingClientRect();
      width = rect.width;
      height = rect.height;
      if (!width || !height) return;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      context.setTransform(dpr, 0, 0, dpr, 0, 0);
      draw();
    }

    if (motion) motion.addEventListener("click", () => {
      enabled = !enabled;
      syncMotion();
    });
    canvas.addEventListener("pointerdown", event => {
      if (buildProgress !== null || !event.isPrimary || event.button !== 0) return;
      drag = {id: event.pointerId, x: event.clientX, y: event.clientY};
      canvas.setPointerCapture(event.pointerId);
      syncMotion();
    });
    canvas.addEventListener("pointermove", event => {
      if (!drag || event.pointerId !== drag.id) return;
      yaw += (event.clientX - drag.x) * 0.008;
      pitch += (event.clientY - drag.y) * 0.008;
      drag.x = event.clientX;
      drag.y = event.clientY;
      draw();
    });
    function release(event) {
      if (!drag || event.pointerId !== drag.id) return;
      drag = null;
      syncMotion();
    }
    canvas.addEventListener("pointerup", release);
    canvas.addEventListener("pointercancel", release);
    canvas.addEventListener("lostpointercapture", release);
    reducedMotion.addEventListener("change", syncMotion);
    document.addEventListener("visibilitychange", syncMotion);
    if (buildSurface) {
      new MutationObserver(syncBuild).observe(buildSurface, {
        attributes: true, attributeFilter: ["data-build-state", "style"],
      });
      syncBuild();
    }
    resize();
    new ResizeObserver(resize).observe(canvas);
    new IntersectionObserver(([entry]) => {
      inView = entry.isIntersecting;
      syncMotion();
    }).observe(canvas);
    syncMotion();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
