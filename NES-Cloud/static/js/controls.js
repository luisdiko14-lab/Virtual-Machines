"use strict";

(() => {
  const BUTTONS = {
    A: "BUTTON_A", B: "BUTTON_B", SELECT: "BUTTON_SELECT", START: "BUTTON_START",
    UP: "BUTTON_UP", DOWN: "BUTTON_DOWN", LEFT: "BUTTON_LEFT", RIGHT: "BUTTON_RIGHT",
  };
  const KEY_MAP = {
    ArrowUp: "UP", ArrowDown: "DOWN", ArrowLeft: "LEFT", ArrowRight: "RIGHT",
    KeyZ: "A", KeyX: "B", Enter: "START", ShiftRight: "SELECT",
  };

  class NESControls {
    constructor(getEngine) {
      this.getEngine = getEngine;
      this.activeSources = new Map();
      this.bound = false;
      this.gamepadFrame = 0;
    }

    button(name, isDown) {
      const engine = this.getEngine();
      const constant = BUTTONS[name];
      if (!engine || !constant) return;
      const method = isDown ? "buttonDown" : "buttonUp";
      engine[method](1, window.jsnes.Controller[constant]);
    }

    setSource(name, source, isDown) {
      let sources = this.activeSources.get(name);
      if (!sources) {
        sources = new Set();
        this.activeSources.set(name, sources);
      }
      const wasPressed = sources.size > 0;
      if (isDown) sources.add(source);
      else sources.delete(source);
      const pressed = sources.size > 0;
      if (pressed !== wasPressed) this.button(name, pressed);
      if (!pressed) this.activeSources.delete(name);
    }

    bind() {
      if (this.bound) return;
      this.bound = true;
      window.addEventListener("keydown", (event) => {
        if (event.target instanceof HTMLElement && event.target.matches("input, textarea, select, [contenteditable='true']")) return;
        const name = KEY_MAP[event.code];
        if (!name) return;
        event.preventDefault();
        this.setSource(name, "keyboard", true);
      });
      window.addEventListener("keyup", (event) => {
        const name = KEY_MAP[event.code];
        if (!name) return;
        event.preventDefault();
        this.setSource(name, "keyboard", false);
      });
      window.addEventListener("blur", () => this.releaseAll());

      document.querySelectorAll("[data-button]").forEach((control) => {
        const name = control.dataset.button;
        const down = (event) => {
          event.preventDefault();
          control.setPointerCapture?.(event.pointerId);
          control.classList.add("is-pressed");
          this.setSource(name, `pointer-${event.pointerId}`, true);
        };
        const up = (event) => {
          event.preventDefault();
          control.classList.remove("is-pressed");
          this.setSource(name, `pointer-${event.pointerId}`, false);
        };
        control.addEventListener("pointerdown", down);
        control.addEventListener("pointerup", up);
        control.addEventListener("pointercancel", up);
        control.addEventListener("lostpointercapture", up);
        control.addEventListener("contextmenu", (event) => event.preventDefault());
      });
      this.pollGamepad();
    }

    releaseAll() {
      for (const name of this.activeSources.keys()) this.button(name, false);
      this.activeSources.clear();
      document.querySelectorAll("[data-button].is-pressed").forEach((el) => el.classList.remove("is-pressed"));
    }

    pollGamepad() {
      const poll = () => {
        const engineReady = Boolean(this.getEngine());
        const pads = engineReady ? navigator.getGamepads?.() || [] : [];
        const pad = Array.from(pads).find(Boolean);
        if (pad) {
          const names = ["B", "A", "SELECT", "START", null, null, null, null, "UP", "DOWN", "LEFT", "RIGHT"];
          names.forEach((name, index) => {
            if (!name) return;
            const down = Boolean(pad.buttons[index]?.pressed);
            this.setSource(name, "gamepad", down);
          });
        } else {
          for (const name of ["A", "B", "SELECT", "START", "UP", "DOWN", "LEFT", "RIGHT"]) {
            this.setSource(name, "gamepad", false);
          }
        }
        this.gamepadFrame = window.setTimeout(poll, engineReady ? 33 : 250);
      };
      poll();
    }
  }

  window.NESControls = NESControls;
})();