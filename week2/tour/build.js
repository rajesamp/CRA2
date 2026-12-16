(() => {
  "use strict";

  const names = {trace: "Trace", evidence: "Evidence", review: "Review"};
  const approachTime = 540;
  const lingerTime = 650;
  const unwrittenText = "cra2-unwritten";
  let run = null;

  const clamp = (value, min, max) => Math.max(min, Math.min(max, value));
  const mix = (from, to, fraction) => from + (to - from) * fraction;

  function clear() {
    if (!run) return;
    if (run.observer) run.observer.disconnect();
    window.removeEventListener("resize", run.invalidate);
    cancelAnimationFrame(run.pendingFrame);
    if (run.highlight) CSS.highlights.delete(unwrittenText);
    for (const piece of run.pieces) {
      delete piece.node.dataset.buildRole;
      delete piece.node.dataset.buildState;
      piece.node.style.removeProperty("--build-fill");
      if (piece.typing) {
        piece.node.classList.remove("build-typing");
        piece.node.style.removeProperty("--type-mask");
      }
      piece.node.inert = piece.wasInert;
    }
    run.scene.classList.remove("is-building");
    run.layer.remove();
    run = null;
  }

  function createRun(scene) {
    const layer = document.createElement("div");
    layer.className = "build-layer";
    layer.setAttribute("aria-hidden", "true");
    const pieces = [];
    for (const node of scene.querySelectorAll("[data-build]")) {
      const [role, startText, endText] = node.dataset.build.trim().split(/\s+/);
      const start = Number(startText);
      const end = Number(endText);
      if (!Object.hasOwn(names, role) || !Number.isFinite(start) || !Number.isFinite(end) || end <= start) continue;
      const typing = node.matches("h1, h2, .lead, .question, .notes li");
      if (typing) node.classList.add("build-typing");
      pieces.push({node, role, start, end, typing, wasInert: node.inert});
      node.dataset.buildRole = role;
    }
    const agents = [];
    for (const [role, name] of Object.entries(names)) {
      const tasks = pieces.filter(piece => piece.role === role).sort((a, b) => a.start - b.start);
      if (!tasks.length) continue;
      const cursor = document.createElement("div");
      cursor.className = "agent-cursor";
      cursor.dataset.role = role;
      const label = document.createElement("span");
      label.textContent = name;
      cursor.append(label);
      layer.append(cursor);
      agents.push({cursor, tasks});
    }
    scene.classList.add("is-building");
    scene.append(layer);

    const state = {scene, layer, pieces, agents, dirty: true, elapsed: 0, pendingFrame: 0};
    if (window.Highlight && window.CSS?.highlights) {
      state.highlight = new Highlight();
      CSS.highlights.set(unwrittenText, state.highlight);
    }
    state.invalidate = () => {
      state.dirty = true;
      if (!state.pendingFrame) {
        state.pendingFrame = requestAnimationFrame(() => {
          state.pendingFrame = 0;
          if (run === state) render(scene, state.elapsed);
        });
      }
    };
    if (window.ResizeObserver) {
      state.observer = new ResizeObserver(state.invalidate);
      for (const element of [scene, ...pieces.map(piece => piece.node), ...agents.map(agent => agent.cursor)]) {
        state.observer.observe(element);
      }
    }
    window.addEventListener("resize", state.invalidate);
    return state;
  }

  // Preserve rich text and native wrapping. Measure the original text nodes
  // once per layout, including the different fonts in a headline or label.
  function measureText(piece) {
    const walker = document.createTreeWalker(piece.node, NodeFilter.SHOW_TEXT);
    const range = document.createRange();
    const glyphs = [];
    const lines = [];
    let line;
    let text;
    while ((text = walker.nextNode())) {
      let offset = 0;
      for (const character of text.data) {
        range.setStart(text, offset);
        offset += character.length;
        range.setEnd(text, offset);
        const rect = range.getBoundingClientRect();
        if (!rect.width || !rect.height) continue;
        const middle = (rect.top + rect.bottom) / 2;
        if (!line || Math.abs(middle - line.middle) > rect.height * .55) {
          line = {middle, top: rect.top, bottom: rect.bottom};
          lines.push(line);
        }
        glyphs.push({text, offset, left: rect.left, right: rect.right, middle, line: lines.length - 1});
      }
    }
    piece.glyphs = glyphs;
    piece.lines = lines;
    piece.count = -1;
    if (!piece.unwritten) {
      piece.unwritten = document.createRange();
      piece.unwritten.selectNodeContents(piece.node);
    }
  }

  function measure(state) {
    state.bounds = state.layer.getBoundingClientRect();
    for (const piece of state.pieces) {
      piece.bounds = piece.node.getBoundingClientRect();
      if (piece.typing) measureText(piece);
    }
    for (const agent of state.agents) {
      agent.width = agent.cursor.offsetWidth;
      agent.height = agent.cursor.offsetHeight;
    }
    state.dirty = false;
  }

  function drawText(piece, progress, phase) {
    if (phase !== "working") {
      if (run.highlight) run.highlight.delete(piece.unwritten);
      piece.count = -1;
      return;
    }
    const count = Math.floor(progress * piece.glyphs.length);
    if (count === piece.count || !piece.glyphs.length) return;
    piece.count = count;
    const glyph = piece.glyphs[Math.max(0, count - 1)];
    if (run.highlight) {
      if (count) piece.unwritten.setStart(glyph.text, glyph.offset);
      else piece.unwritten.setStart(piece.node, 0);
      run.highlight.add(piece.unwritten);
    } else {
      // Native highlights mask individual glyphs. Older browsers clip at the
      // same cached caret and include every previously finished visual line.
      const line = piece.lines[glyph.line];
      const prior = piece.lines[glyph.line - 1];
      const y = prior ? (prior.bottom + line.top) / 2 - piece.bounds.top : -20;
      const next = piece.lines[glyph.line + 1];
      const bottom = next ? (line.bottom + next.top) / 2 - piece.bounds.top : piece.bounds.height + 20;
      const x = (count ? glyph.right : glyph.left) - piece.bounds.left;
      piece.node.style.setProperty("--type-mask", `polygon(-20px -20px, 110% -20px, 110% ${y}px, ${x}px ${y}px, ${x}px ${bottom}px, -20px ${bottom}px)`);
    }
  }

  function drawPiece(piece, time) {
    const progress = clamp((time - piece.start) / (piece.end - piece.start), 0, 1);
    const phase = time < piece.start ? "queued" : time < piece.end ? "working" : "done";
    if (piece.phase !== phase) {
      piece.phase = phase;
      piece.node.dataset.buildState = phase;
      piece.node.inert = piece.wasInert || phase !== "done";
    }
    const fill = (100 * progress).toFixed(1) + "%";
    if (piece.fill !== fill) {
      piece.fill = fill;
      piece.node.style.setProperty("--build-fill", fill);
    }
    if (piece.typing) drawText(piece, progress, phase);
  }

  function point(piece, progress, bounds) {
    if (piece.glyphs?.length) {
      const count = Math.floor(progress * piece.glyphs.length);
      const glyph = piece.glyphs[Math.max(0, count - 1)];
      return {x: (count ? glyph.right : glyph.left) - bounds.left, y: glyph.middle - bounds.top};
    }
    const rect = piece.bounds;
    const inset = Math.min(10, rect.width / 5);
    return {
      x: rect.left - bounds.left + mix(inset, rect.width - inset, progress),
      y: rect.top - bounds.top + rect.height * (0.44 + 0.08 * Math.sin(progress * Math.PI)),
    };
  }

  function moveCursor(agent, time, bounds) {
    let last = null;
    let next = null;
    for (const task of agent.tasks) {
      if (task.start <= time) last = task;
      else { next = task; break; }
    }
    const working = last && time < last.end;
    const arriving = next && time >= next.start - approachTime;
    const holding = last && time < last.end + lingerTime;
    const visible = Boolean(working || arriving || holding);
    agent.cursor.classList.toggle("is-active", visible);
    if (!visible) return;

    let position;
    if (working) {
      position = point(last, (time - last.start) / (last.end - last.start), bounds);
    } else if (arriving) {
      const destination = point(next, 0, bounds);
      const departure = last && next.start - last.end <= approachTime + lingerTime
        ? point(last, 1, bounds)
        : {x: destination.x - 42, y: destination.y + 24};
      const start = Math.max(0, next.start - approachTime, last ? last.end : 0);
      const t = clamp((time - start) / Math.max(1, next.start - start), 0, 1);
      const eased = t * t * (3 - 2 * t);
      position = {x: mix(departure.x, destination.x, eased), y: mix(departure.y, destination.y, eased)};
    } else {
      position = point(last, 1, bounds);
    }
    const flip = position.x > bounds.width - agent.width;
    agent.cursor.classList.toggle("is-flipped", flip);
    const x = clamp(flip ? position.x - agent.width : position.x, 0, bounds.width - agent.width);
    const y = clamp(position.y, 0, bounds.height - agent.height);
    agent.cursor.style.transform = `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0)`;
  }

  function render(scene, elapsedMs) {
    if (!scene || !scene.isConnected || scene.hidden) {
      clear();
      return;
    }
    if (!run || run.scene !== scene) {
      clear();
      run = createRun(scene);
    }
    run.elapsed = Math.max(0, elapsedMs);
    if (run.dirty) measure(run);
    for (const piece of run.pieces) drawPiece(piece, run.elapsed);
    for (const agent of run.agents) moveCursor(agent, run.elapsed, run.bounds);
  }

  window.CRA2Build = {render, clear};
})();
