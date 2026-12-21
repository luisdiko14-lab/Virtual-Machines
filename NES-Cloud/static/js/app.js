"use strict";

(() => {
  const $ = (selector) => document.querySelector(selector);
  const $$ = (selector) => Array.from(document.querySelectorAll(selector));
  const byId = (id) => document.getElementById(id);
  const initialNode = byId("initialGames");
  let games = [];
  try { games = JSON.parse(initialNode.textContent); } catch { games = []; }

  let currentGame = null;
  let player = null;
  let controls = null;
  let preferences = { volume: 0.35, pixelScale: "fit", autoSave: true };
  let autoSaveTimer = 0;
  let saving = false;
  let saveAvailable = false;

  function toast(message, type = "") {
    const node = document.createElement("div");
    node.className = `toast ${type ? `is-${type}` : ""}`;
    node.textContent = message;
    byId("toastRegion").append(node);
    window.setTimeout(() => node.remove(), 4400);
  }

  function screenMessage(message) {
    const node = byId("screenToast");
    node.textContent = message;
    node.classList.add("is-shown");
    window.setTimeout(() => node.classList.remove("is-shown"), 1800);
  }

  function setView(view) {
    const panel = $(`[data-view-panel="${view}"]`);
    if (!panel) return;
    $$("[data-view-panel]").forEach((item) => item.classList.toggle("is-visible", item === panel));
    $$("[data-view]").forEach((item) => item.classList.toggle("is-active", item.dataset.view === view && item.classList.contains("nav-item")));
    byId("topViewName").textContent = ({ play: "PLAYER", library: "LIBRARY", saves: "SAVE DATA", settings: "SYSTEM" })[view] || "PLAYER";
    if (view === "saves") refreshSaveList();
    if (view === "library") renderLibrary();
  }

  function applyPixelScale() {
    const frame = byId("screenFrame");
    const canvas = byId("gameScreen");
    if (preferences.pixelScale !== "integer") {
      canvas.style.width = "100%";
      canvas.style.height = "100%";
      return;
    }
    const scale = Math.max(1, Math.floor(Math.min(frame.clientWidth / 256, frame.clientHeight / 240)));
    canvas.style.width = `${256 * scale}px`;
    canvas.style.height = `${240 * scale}px`;
  }

  function setPlayerState(active, running = false, paused = false) {
    byId("startButton").disabled = !currentGame;
    byId("pauseButton").disabled = !running;
    byId("stopButton").disabled = !active;
    byId("restartButton").disabled = !active;
    byId("saveButton").disabled = !active;
    byId("loadButton").disabled = !currentGame || !saveAvailable;
    byId("pauseButton").innerHTML = paused ? '<span class="button-glyph">▶</span> Resume' : '<span class="button-glyph">Ⅱ</span> Pause';
    byId("playerLed").classList.toggle("is-live", running && !paused);
    byId("playerStatus").textContent = !active ? "READY" : paused ? "PAUSED" : running ? "PLAYING" : "STOPPED";
  }

  function renderGamePreviews() {
    byId("shelfCount").textContent = games.length;
    const preview = byId("shelfPreview");
    preview.replaceChildren();
    if (!games.length) {
      const empty = document.createElement("p");
      empty.className = "empty-shelf";
      empty.textContent = "Your library is empty for now.";
      preview.append(empty);
      return;
    }
    games.slice(0, 5).forEach((game) => {
      const chip = document.createElement("button");
      chip.className = "game-chip";
      chip.type = "button";
      chip.innerHTML = '<span class="game-chip-mark" aria-hidden="true">N</span><span><strong></strong><small></small></span>';
      chip.querySelector("strong").textContent = game.title;
      chip.querySelector("small").textContent = `MAPPER ${game.mapper} · ${formatBytes(game.bytes)}`;
      chip.addEventListener("click", () => playGame(game.id));
      preview.append(chip);
    });
  }

  function formatBytes(bytes) {
    if (!Number.isFinite(Number(bytes))) return "—";
    const size = Number(bytes);
    return size >= 1024 * 1024 ? `${(size / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(size / 1024))} KB`;
  }

  function renderLibrary() {
    const grid = byId("libraryGrid");
    const query = byId("librarySearch").value.trim().toLowerCase();
    const visible = games.filter((game) => `${game.title} ${game.filename}`.toLowerCase().includes(query));
    byId("libraryCount").textContent = `${visible.length} GAME${visible.length === 1 ? "" : "S"}`;
    grid.replaceChildren();
    if (!visible.length) {
      const empty = document.createElement("div");
      empty.className = "library-empty glass-panel";
      empty.innerHTML = '<div class="empty-console small-console">NES</div><h2></h2><p></p><button class="button button-play" data-view="play" type="button">Add a game</button>';
      empty.querySelector("h2").textContent = games.length ? "No match on this shelf." : "A fresh cartridge shelf.";
      empty.querySelector("p").textContent = games.length ? "Try a different title." : "Use a direct URL for a game you have the right to play.";
      empty.querySelector("button").addEventListener("click", () => setView("play"));
      grid.append(empty);
      return;
    }
    visible.forEach((game) => {
      const card = document.createElement("article");
      card.className = "library-card glass-panel";
      card.innerHTML = '<div class="library-card-art" aria-hidden="true"><span>NES</span></div><div class="library-card-info"><div><h3></h3><small></small></div></div><div class="library-card-actions"><button class="button button-play play-game">Play</button><button class="button danger-button delete-game" title="Remove game">Remove</button></div>';
      card.querySelector("h3").textContent = game.title;
      card.querySelector("small").textContent = `${game.format} · MAPPER ${game.mapper} · ${formatBytes(game.bytes)}`;
      card.querySelector(".play-game").addEventListener("click", () => playGame(game.id));
      card.querySelector(".delete-game").addEventListener("click", () => removeGame(game));
      grid.append(card);
    });
  }

  async function refreshGames() {
    const result = await NESSaves.request("/api/roms");
    games = result.games;
    renderGamePreviews();
    renderLibrary();
    if (currentGame) {
      currentGame = games.find((game) => game.id === currentGame.id) || null;
      if (!currentGame) stopGame(false);
    }
  }

  async function removeGame(game) {
    if (!window.confirm(`Remove ${game.title} and its save data from this guest library?`)) return;
    try {
      await NESSaves.request(`/api/roms/${encodeURIComponent(game.id)}`, { method: "DELETE" });
      if (currentGame?.id === game.id) await stopGame(true);
      await refreshGames();
      toast("Game and associated save data removed.", "good");
    } catch (error) { toast(error.message, "error"); }
  }

  async function pollDownload(jobId) {
    byId("downloadProgress").hidden = false;
    byId("downloadError").hidden = true;
    byId("downloadButton").disabled = true;
    while (true) {
      const result = await NESSaves.request(`/api/downloads/${encodeURIComponent(jobId)}`);
      const total = Number(result.totalBytes || 0);
      const received = Number(result.progressBytes || 0);
      const percent = total ? Math.min(99, Math.floor(received * 100 / total)) : 0;
      byId("downloadBar").style.width = `${percent}%`;
      byId("downloadPercent").textContent = total ? `${percent}%` : "···";
      byId("downloadLabel").textContent = result.status === "queued" ? "Waiting for a download slot…" : `Checking ROM · ${formatBytes(received)}${total ? ` / ${formatBytes(total)}` : ""}`;
      if (result.status === "failed") throw new Error(result.error || "The ROM download failed.");
      if (result.status === "complete") {
        byId("downloadBar").style.width = "100%";
        byId("downloadPercent").textContent = "100%";
        await refreshGames();
        toast(`${result.game.title} added to your library.`, "good");
        await playGame(result.romId);
        return;
      }
      await new Promise((resolve) => window.setTimeout(resolve, 750));
    }
  }

  byId("zipImportForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const input = byId("zipFile");
    const button = byId("zipImportButton");
    const errorBox = byId("zipImportError");
    errorBox.hidden = true;
    const file = input.files?.[0];
    if (!file) return;
    if (!/\.(zip|nes)$/i.test(file.name)) {
      errorBox.textContent = "Choose a .nes cartridge or .zip archive.";
      errorBox.hidden = false;
      return;
    }
    if (file.size > 64 * 1024 * 1024) {
      errorBox.textContent = "File uploads are limited to 64 MiB.";
      errorBox.hidden = false;
      return;
    }
    button.disabled = true;
    button.textContent = "Importing…";
    try {
      const form = new FormData();
      form.append("file", file, file.name);
      const response = await fetch("/api/import/zip", { method: "POST", body: form, credentials: "same-origin", cache: "no-store" });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.error || `ZIP import failed (${response.status}).`);
      await refreshGames();
      toast(`${result.count} game${result.count === 1 ? "" : "s"} imported and added to your library.`, "good");
      input.value = "";
      if (result.imported?.length) {
        const first = result.imported[0];
        const game = games.find((item) => item.id === first.id);
        if (game) await playGame(game.id);
      }
    } catch (error) {
      errorBox.textContent = error.message;
      errorBox.hidden = false;
      toast(error.message, "error");
    } finally {
      button.disabled = false;
      button.textContent = "Unzip & add";
    }
  });

  byId("downloadForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = byId("downloadButton");
    const errorBox = byId("downloadError");
    errorBox.hidden = true;
    button.disabled = true;
    byId("downloadProgress").hidden = false;
    byId("downloadLabel").textContent = "Starting secure download…";
    byId("downloadBar").style.width = "3%";
    try {
      const result = await NESSaves.request("/api/downloads", {
        method: "POST",
        body: JSON.stringify({ url: byId("romUrl").value.trim() }),
      });
      await pollDownload(result.jobId);
      byId("romUrl").value = "";
    } catch (error) {
      errorBox.textContent = error.message;
      errorBox.hidden = false;
      toast(error.message, "error");
    } finally {
      button.disabled = false;
      window.setTimeout(() => { byId("downloadProgress").hidden = true; }, 2500);
    }
  });

  async function playGame(romId) {
    const game = games.find((item) => item.id === romId);
    if (!game) return;
    if (currentGame && currentGame.id !== game.id) await persistCurrent("auto").catch(() => {});
    try {
      controls?.releaseAll();
      byId("screenEmpty").hidden = true;
      byId("playerStatus").textContent = "LOADING";
      const response = await fetch(`/api/roms/${encodeURIComponent(game.id)}`, { credentials: "same-origin", cache: "no-store" });
      if (!response.ok) throw new Error(response.status === 404 ? "This game is no longer in your library." : "Could not load the game ROM.");
      const bytes = await response.arrayBuffer();
      const stored = await NESSaves.get(game.id);
      player?.stop();
      currentGame = game;
      player = new NESPlayer(byId("gameScreen"), {
        onStatus: (renderer) => {
          byId("gpuStatus").textContent = renderer.hardware ? `Hardware · ${renderer.name}` : renderer.name;
        },
      });
      controls ||= new NESControls(() => player?.nes || null);
      controls.bind();
      await player.start(bytes, stored.save, preferences.volume);
      saveAvailable = Boolean(stored.save);
      byId("currentGameTitle").textContent = game.title;
      byId("screenEmpty").hidden = true;
      byId("saveSummary").textContent = stored.save ? `Last checkpoint ${new Date(stored.save.updatedAt).toLocaleString()}` : "No save point yet. Progress will auto-save.";
      setPlayerState(true, true, false);
      setView("play");
      screenMessage(stored.save ? "Progress restored" : "Press start");
      startAutoSave();
      refreshSaveList();
    } catch (error) {
      byId("screenEmpty").hidden = false;
      byId("playerStatus").textContent = "ERROR";
      setPlayerState(false);
      toast(`Could not start ${game.title}: ${error.message}`, "error");
    }
  }

  async function persistCurrent(kind = "auto") {
    if (!player || !currentGame || saving) return false;
    saving = true;
    try {
      const state = player.saveState();
      const result = await NESSaves.put(currentGame.id, state, kind);
      saveAvailable = true;
      const updated = new Date(result.updatedAt).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
      byId("saveSummary").textContent = `Saved at ${updated} · ${kind === "manual" ? "Manual checkpoint" : "Auto checkpoint"}`;
      byId("loadButton").disabled = false;
      return true;
    } finally {
      saving = false;
    }
  }

  async function saveCurrent(kind = "manual") {
    try {
      const saved = await persistCurrent(kind);
      if (saved && kind === "manual") toast("Checkpoint saved.", "good");
    } catch (error) { toast(`Save failed: ${error.message}`, "error"); }
  }

  async function loadCurrentSave() {
    if (!currentGame) return;
    try {
      const result = await NESSaves.get(currentGame.id);
      if (!result.save) throw new Error("This game has no saved progress yet.");
      if (!player) {
        await playGame(currentGame.id);
      } else {
        await player.loadState(result.save);
        setPlayerState(true, true, false);
      }
      toast("Saved progress loaded.", "good");
    } catch (error) { toast(error.message, "error"); }
  }

  function startAutoSave() {
    window.clearInterval(autoSaveTimer);
    if (preferences.autoSave) autoSaveTimer = window.setInterval(() => saveCurrent("auto"), 90000);
  }

  async function stopGame(save = true) {
    if (save && player && currentGame) await persistCurrent("auto").catch((error) => toast(`Could not save before stopping: ${error.message}`, "error"));
    window.clearInterval(autoSaveTimer);
    controls?.releaseAll();
    player?.stop();
    player = null;
    currentGame = null;
    saveAvailable = false;
    byId("currentGameTitle").textContent = "Choose a game";
    byId("screenEmpty").hidden = false;
    byId("saveSummary").textContent = "Choose a game to see its save data.";
    setPlayerState(false);
  }

  byId("startButton").addEventListener("click", async () => {
    if (!currentGame) return toast("Choose a game from your library first.");
    if (!player) return playGame(currentGame.id);
    try {
      await player.audio.resume();
      if (player.paused) player.pause();
      setPlayerState(true, true, false);
    } catch (error) { toast(error.message, "error"); }
  });
  byId("pauseButton").addEventListener("click", async () => {
    if (!player) return;
    try { if (player.paused) await player.audio.resume(); } catch { /* Audio may be unavailable; pause state still works. */ }
    const paused = player.pause();
    setPlayerState(true, true, paused);
    if (paused) await saveCurrent("auto");
  });
  byId("stopButton").addEventListener("click", () => stopGame(true));
  byId("restartButton").addEventListener("click", async () => {
    if (!player) return;
    try {
      await persistCurrent("auto");
      await player.restart();
      saveAvailable = true;
      setPlayerState(true, true, false);
      screenMessage("Game restarted");
    } catch (error) { toast(`Restart failed: ${error.message}`, "error"); }
  });
  byId("fullscreenButton").addEventListener("click", async () => {
    const frame = byId("screenFrame");
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await frame.requestFullscreen();
    } catch (error) { toast(`Fullscreen unavailable: ${error.message}`, "error"); }
  });
  byId("saveButton").addEventListener("click", () => saveCurrent("manual"));
  byId("loadButton").addEventListener("click", loadCurrentSave);
  byId("librarySearch").addEventListener("input", renderLibrary);
  $$("[data-view]").forEach((item) => item.addEventListener("click", () => setView(item.dataset.view)));

  async function refreshSaveList() {
    const container = byId("saveList");
    try {
      await refreshGames();
      container.replaceChildren();
      if (!games.length) {
        const empty = document.createElement("p");
        empty.className = "muted-copy";
        empty.textContent = "Add a game to create its first save record.";
        container.append(empty);
        return;
      }
      for (const game of games) {
        const result = await NESSaves.get(game.id);
        const row = document.createElement("div");
        row.className = "save-row";
        const details = document.createElement("div");
        const title = document.createElement("strong");
        const stamp = document.createElement("small");
        title.textContent = game.title;
        stamp.textContent = result.save ? `Saved ${new Date(result.save.updatedAt).toLocaleString()} · SRAM included` : "No checkpoint yet";
        details.append(title, stamp);
        const actions = document.createElement("div");
        actions.className = "actions-inline";
        const saveButton = document.createElement("button");
        saveButton.className = "button button-quiet";
        saveButton.type = "button";
        saveButton.textContent = "Save now";
        saveButton.addEventListener("click", async () => {
          try {
            if (currentGame?.id !== game.id || !player) await playGame(game.id);
            if (currentGame?.id === game.id && player) await saveCurrent("manual");
          } catch (error) { toast(`Save failed: ${error.message}`, "error"); }
        });
        const loadButton = document.createElement("button");
        loadButton.className = "button button-light";
        loadButton.type = "button";
        loadButton.textContent = result.save ? "Load" : "Play";
        loadButton.addEventListener("click", () => result.save && currentGame?.id === game.id ? loadCurrentSave() : playGame(game.id));
        actions.append(saveButton, loadButton);
        row.append(details, actions);
        container.append(row);
      }
    } catch (error) {
      container.textContent = error.message;
      toast(`Save list unavailable: ${error.message}`, "error");
    }
  }

  async function loadPreferences() {
    try {
      const result = await NESSaves.preferences();
      preferences = { ...preferences, ...result.preferences };
      byId("volumeLevel").value = Math.round(preferences.volume * 100);
      byId("volumeOutput").value = `${Math.round(preferences.volume * 100)}%`;
      byId("pixelScale").value = preferences.pixelScale;
      byId("autoSaveToggle").checked = preferences.autoSave;
      player?.audio.setVolume(preferences.volume);
      applyPixelScale();
      startAutoSave();
    } catch (error) { toast(`Could not load preferences: ${error.message}`, "error"); }
  }

  byId("volumeLevel").addEventListener("input", () => {
    const volume = Number(byId("volumeLevel").value) / 100;
    byId("volumeOutput").value = `${Math.round(volume * 100)}%`;
    player?.audio.setVolume(volume);
  });
  byId("saveSettings").addEventListener("click", async () => {
    preferences = {
      volume: Number(byId("volumeLevel").value) / 100,
      pixelScale: byId("pixelScale").value,
      autoSave: byId("autoSaveToggle").checked,
    };
    try {
      await NESSaves.savePreferences(preferences);
      player?.audio.setVolume(preferences.volume);
      applyPixelScale();
      startAutoSave();
      toast("Playback preferences saved.", "good");
    } catch (error) { toast(error.message, "error"); }
  });

  async function loadHardware() {
    byId("browserMemory").textContent = navigator.deviceMemory ? `~${navigator.deviceMemory} GiB reported` : "Not disclosed by browser";
    byId("browserCores").textContent = navigator.hardwareConcurrency ? `${navigator.hardwareConcurrency} logical threads` : "Not disclosed by browser";
    byId("gpuStatus").textContent = "WebGL renderer check on game start";
    try {
      const result = await NESSaves.request("/api/hardware");
      const server = result.server;
      byId("runnerStatus").textContent = `${server.memoryLimitGiB} GiB cap · ${server.memoryAvailableGiB} GiB free · ${server.cpuCoresAvailable} cores`;
      byId("archiveStatus").textContent = "ARCHIVE READY";
      byId("syncDetail").textContent = "Changes sync with this session";
      byId("engineStatus").textContent = result.engine.ready ? `JSNES ${result.engine.version}` : "ENGINE MISSING";
      byId("defaultAllocation").textContent = `${result.defaultAllocation.requestedRamGiB} GiB · ${result.defaultAllocation.requestedCores} core`;
      byId("premiumAvailability").textContent = result.premiumAllocation.available
        ? "12 GiB · 3 cores available"
        : "Needs 12 GiB + 3 cores";
      if (!result.premiumConfigured) byId("premiumOpen").title = "Premium is not configured on this server";
      if (result.allocation.tier === "premium") {
        document.body.classList.add("premium-unlocked");
        byId("premiumBadge").hidden = false;
      }
    } catch (error) {
      byId("runnerStatus").textContent = "Unavailable";
      toast(`Hardware status unavailable: ${error.message}`, "error");
    }
  }

  const premiumDialog = byId("premiumDialog");
  function openPremium() {
    byId("premiumResult").textContent = "";
    premiumDialog.showModal();
    byId("premiumPassword").focus();
  }
  byId("premiumOpen").addEventListener("click", openPremium);
  byId("headerPremium").addEventListener("click", openPremium);
  byId("premiumClose").addEventListener("click", () => premiumDialog.close());
  premiumDialog.addEventListener("click", (event) => {
    if (event.target === premiumDialog) premiumDialog.close();
  });
  byId("premiumForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = event.currentTarget.querySelector("button[type=submit]");
    const message = byId("premiumResult");
    button.disabled = true;
    message.textContent = "Verifying securely…";
    try {
      const result = await NESSaves.request("/api/premium/verify", {
        method: "POST",
        body: JSON.stringify({ password: byId("premiumPassword").value }),
      });
      byId("premiumPassword").value = "";
      document.body.classList.add("premium-unlocked");
      byId("premiumBadge").hidden = false;
      message.textContent = `Access verified. Runner sees ${result.allocation.hostRamAvailableGiB} GiB and ${result.allocation.hostCoresAvailable} cores; per-guest hardware limits are not enforceable on this shared runner.`;
      toast("Premium access verified for this guest profile.", "good");
      loadHardware();
    } catch (error) {
      byId("premiumPassword").value = "";
      message.textContent = error.message;
    } finally { button.disabled = false; }
  });

  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden" && preferences.autoSave && player) saveCurrent("auto");
  });
  if ("ResizeObserver" in window) new ResizeObserver(applyPixelScale).observe(byId("screenFrame"));
  else window.addEventListener("resize", applyPixelScale);
  window.addEventListener("pagehide", () => {
    if (preferences.autoSave && player) {
      try {
        const blob = new Blob([JSON.stringify({ state: player.saveState(), kind: "auto" })], { type: "application/json" });
        navigator.sendBeacon(`/api/saves/${encodeURIComponent(currentGame.id)}`, blob);
      } catch (error) { console.warn("Final save beacon was not created.", error); }
    }
  });

  renderGamePreviews();
  renderLibrary();
  setPlayerState(false);
  loadPreferences();
  loadHardware();
  NESSaves.request("/api/health").then((status) => {
    if (!status.engine.ready) {
      byId("engineStatus").textContent = "ENGINE MISSING";
      toast("JSNES bundle is missing; the game player cannot start.", "error");
    }
  }).catch((error) => toast(`Engine health check failed: ${error.message}`, "error"));
})();