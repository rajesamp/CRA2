(() => {
  "use strict";

  const publicIntro = document.documentElement.hasAttribute("data-cra2-intro");
  const seenKey = publicIntro ? "cra2:homepage-intro-seen:v1" : "cra2:tour-team-build:v1";
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  const publicReplay = publicIntro && location.hash === "#build";
  const isEntrance = !location.hash || location.hash === "#home";
  const returning = performance.getEntriesByType("navigation")[0]?.type === "back_forward";
  let storage;
  let seen = false;
  try {
    storage = publicIntro ? window.localStorage : window.sessionStorage;
    seen = storage.getItem(seenKey) === "1";
  } catch { /* Private browsing can disable storage. */ }

  function rememberVisit() {
    try { storage?.setItem(seenKey, "1"); } catch { /* Sign-in also works without storage. */ }
  }

  function signIn() {
    rememberVisit();
    window.location.replace("/login");
  }

  if (publicIntro && !publicReplay && (seen || motion.matches || returning)) {
    signIn();
    return;
  }
  const autoStart = publicIntro || (!motion.matches && !returning && (location.hash === "#build" || (isEntrance && !seen)));
  if (autoStart) document.documentElement.classList.add("build-pending");
  // Restore the static document even if a deferred script fails to initialize.
  window.addEventListener("load", () => document.documentElement.classList.remove("build-pending"), {once: true});
  document.addEventListener("DOMContentLoaded", init, {once: true});

  function init() {
    // Both replay windows use the same scale so the five one-minute samples
    // can be compared directly against the 60-second target.
    for (const chart of document.querySelectorAll("[data-ages]")) {
      for (const age of chart.dataset.ages.split(" ")) {
        const bar = document.createElement("i");
        bar.style.setProperty("--seconds", age);
        chart.append(bar);
      }
    }
    const scenes = [...document.querySelectorAll(".scene")];
    const cards = [...document.querySelectorAll(".index-card")];
    const player = document.querySelector("#player");
    const playToggle = document.querySelector("#play-toggle");
    const playState = document.querySelector("#play-state");
    const progress = document.querySelector("#progress");
    const clock = document.querySelector("#build-clock");
    const speedButton = document.querySelector("#speed");
    const skip = document.querySelector("#skip-build");
    const previous = document.querySelector("#previous");
    const next = document.querySelector("#next");
    const members = [...player.querySelectorAll("[data-member]")];
    const durations = scenes.map((_, index) => index === 0 ? 7500 : 12000);
    const totalDuration = durations.reduce((sum, duration) => sum + duration, 0);
    const durationText = formatTime(Math.ceil(totalDuration / 1000) * 1000);
    const starts = durations.map((_, index) => durations.slice(0, index).reduce((sum, n) => sum + n, 0));
    const last = scenes.length - 1;
    let current = 0;
    let elapsed = 0;
    let playing = false;
    let building = false;
    let speed = 1;
    let previousTime = 0;
    let frame = 0;
    let lastStatusTick = -1;
    let resumeOnVisible = false;

    function formatTime(ms) {
      const seconds = Math.floor(ms / 1000);
      return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
    }

    function draw() {
      if (building && !motion.matches) window.CRA2Build?.render(scenes[current], elapsed);
      const offset = starts[current] + elapsed;
      progress.style.transform = "scaleX(" + offset / totalDuration + ")";
      // The drawing clock is continuous. Crew readouts only need to change as jobs change.
      const tick = Math.floor(offset / 100);
      if (tick === lastStatusTick) return;
      lastStatusTick = tick;
      const timestamp = offset === totalDuration ? durationText : formatTime(offset);
      clock.textContent = timestamp + " / " + durationText;
      if (!building || motion.matches) return;
      for (const member of members) {
        const selector = '[data-build-role="' + member.dataset.member + '"]';
        const task = scenes[current].querySelector(selector + '[data-build-state="working"]');
        const queued = scenes[current].querySelector(selector + '[data-build-state="queued"]');
        const text = task ? task.dataset.task : queued ? "Queued" : "Done";
        const label = member.querySelector("span");
        if (label.textContent !== text) label.textContent = text;
        member.classList.toggle("working", Boolean(task));
      }
    }

    function syncControls() {
      const complete = current === last && elapsed >= durations[last];
      document.body.classList.toggle("tour-running", building);
      player.classList.toggle("build-dock", building);
      player.hidden = !building && current === 0;
      skip.hidden = !building;
      previous.hidden = building;
      next.hidden = building;
      playToggle.classList.toggle("is-playing", playing);
      playToggle.setAttribute("aria-label", playing ? "Pause build" : building ? "Resume build" : complete ? "Replay build" : "Play chapter build");
      playState.textContent = complete ? "Complete" : playing ? "Playing" : building ? "Paused" : "Chapter " + current + " / " + last;
      next.textContent = current === last ? "Replay build ↻" : "Next chapter →";
      previous.setAttribute("aria-label", current === 1 ? "Back to overview" : "Previous chapter");
      lastStatusTick = -1;
      draw();
    }

    function stopClock() {
      cancelAnimationFrame(frame);
      playing = false;
    }

    function endBuild() {
      stopClock();
      building = false;
      window.CRA2Build?.clear();
      syncControls();
    }

    function show(index, historyMode) {
      window.CRA2Build?.clear();
      current = index;
      elapsed = 0;
      lastStatusTick = -1;
      for (const [i, scene] of scenes.entries()) {
        scene.hidden = i !== current;
        scene.classList.toggle("entering", i === current);
      }
      cards.forEach((card, i) => {
        if (i + 1 === current) card.setAttribute("aria-current", "step");
        else card.removeAttribute("aria-current");
      });
      const hash = "#" + scenes[current].id;
      if (!publicIntro && historyMode && location.hash !== hash) history[historyMode](null, "", hash);
      syncControls();
    }

    function focusTitle() {
      scenes[current].querySelector("h1, h2").focus({preventScroll: true});
    }

    function goToChapter(index) {
      endBuild();
      show(index, "pushState");
      window.scrollTo(0, 0);
      focusTitle();
      if (publicIntro) play();
    }

    function advance(now) {
      if (!playing) return;
      const time = elapsed + Math.max(0, now - previousTime) * speed;
      previousTime = now;
      if (time >= durations[current]) {
        if (current === last) {
          elapsed = durations[current];
          endBuild();
          if (publicIntro) signIn();
          return;
        }
        const remaining = time - durations[current];
        const oldScene = scenes[current];
        const hadFocus = oldScene.contains(document.activeElement);
        const aboveViewport = oldScene.getBoundingClientRect().top < -60;
        show(current + 1, "replaceState");
        elapsed = Math.min(remaining, durations[current]);
        if (aboveViewport) window.scrollTo(0, 0);
        if (hadFocus) playToggle.focus({preventScroll: true});
      } else {
        elapsed = time;
      }
      draw();
      frame = requestAnimationFrame(advance);
    }

    function play() {
      if (playing) return;
      if (!building) elapsed = 0;
      building = true;
      playing = true;
      previousTime = performance.now();
      syncControls();
      frame = requestAnimationFrame(advance);
    }

    function replay() {
      stopClock();
      setTiming("1200");
      rememberVisit();
      show(0, "pushState");
      window.scrollTo(0, 0);
      play();
      playToggle.focus({preventScroll: true});
    }

    function syncLocation(initial) {
      if (publicIntro) {
        if (initial) show(0);
        return;
      }
      endBuild();
      const index = scenes.findIndex(scene => "#" + scene.id === location.hash);
      show(Math.max(0, index));
      if (!initial && location.hash === "#build" && !motion.matches) {
        setTiming("1200");
        rememberVisit();
        window.scrollTo(0, 0);
        play();
        return;
      }
      if (location.hash === "#tour-index") {
        document.querySelector("#tour-index").scrollIntoView();
        if (!initial) document.querySelector("#index-title").focus({preventScroll: true});
      } else if (!initial || index > 0) {
        window.scrollTo(0, 0);
        if (!initial) focusTitle();
      }
    }

    function skipBuild() {
      if (publicIntro) { signIn(); return; }
      endBuild();
      focusTitle();
    }

    document.querySelectorAll('a[href^="#"]').forEach(link => {
      link.addEventListener("click", event => {
        if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        if (link.hash === "#tour-index") {
          if (!publicIntro) endBuild();
          document.querySelector("#tour-index").scrollIntoView();
          document.querySelector("#index-title").focus({preventScroll: true});
        } else if (link.hasAttribute("data-start")) {
          replay();
        } else {
          const index = scenes.findIndex(scene => "#" + scene.id === link.hash);
          if (index < 0) return;
          goToChapter(index);
        }
        event.preventDefault();
      });
    });

    playToggle.addEventListener("click", () => {
      if (playing) { stopClock(); syncControls(); }
      else if (current === last && elapsed >= durations[last]) replay();
      else play();
    });
    skip.addEventListener("click", skipBuild);
    previous.addEventListener("click", () => goToChapter(Math.max(0, current - 1)));
    next.addEventListener("click", () => current === last ? replay() : goToChapter(current + 1));
    speedButton.addEventListener("click", () => {
      speed = speed === 1 ? 2 : 1;
      speedButton.textContent = speed + "×";
      speedButton.setAttribute("aria-label", "Playback speed, " + speed + " times");
    });

    const timingChoices = document.querySelectorAll("[data-ms]");
    function setTiming(value) {
      const late = value === "1200";
      for (const choice of timingChoices) choice.setAttribute("aria-pressed", String(choice.dataset.ms === value));
      const outcome = document.querySelector("#proposed-outcome");
      outcome.textContent = late ? "Order missing" : "Order created";
      outcome.classList.toggle("late", late);
      document.querySelector("#timing-caption").textContent = late
        ? "At 1,200 ms, both payments are authorized. Only the original setting creates an order."
        : "At 200 ms, both payments are authorized and both settings create an order.";
    }
    timingChoices.forEach(button => button.addEventListener("click", () => {
      if (!publicIntro) endBuild();
      setTiming(button.dataset.ms);
    }));

    if (publicIntro) {
      document.querySelectorAll('a[data-intro-skip]').forEach(link => {
        link.addEventListener("click", event => {
          if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
          event.preventDefault();
          signIn();
        });
      });
      window.addEventListener("pageshow", event => { if (event.persisted) signIn(); });
    }

    document.addEventListener("keydown", event => {
      if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
      if (event.key === "Escape" && building) {
        skipBuild();
      } else {
        if (event.target.closest("input, textarea, select, [contenteditable=true], [data-ms]")) return;
        if (event.key === "ArrowLeft" && current > 0) goToChapter(current - 1);
        else if (event.key === "ArrowRight" && current < last) goToChapter(current + 1);
        else return;
      }
      event.preventDefault();
    });

    window.addEventListener("hashchange", () => syncLocation(false));
    document.addEventListener("visibilitychange", () => {
      if (document.hidden && playing) {
        resumeOnVisible = publicIntro;
        stopClock();
        syncControls();
      } else if (!document.hidden && resumeOnVisible) {
        resumeOnVisible = false;
        play();
      }
    });
    window.addEventListener("pagehide", () => { stopClock(); syncControls(); });
    motion.addEventListener("change", () => {
      if (!motion.matches) return;
      if (publicReplay) window.CRA2Build?.clear();
      else if (publicIntro) signIn();
      else endBuild();
    });
    if (location.protocol === "file:") document.querySelector("[data-workspace]").href = "https://change-risk-advisor-2.cloud.run/signin";

    document.documentElement.classList.add("enhanced");
    syncLocation(true);
    if (publicIntro && (!window.CRA2Build || (motion.matches && !publicReplay))) {
      signIn();
    } else if (autoStart && (publicReplay || !motion.matches) && window.CRA2Build) {
      rememberVisit();
      play();
    }
    document.documentElement.classList.remove("build-pending");
  }
})();
