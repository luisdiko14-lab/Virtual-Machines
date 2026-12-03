"use strict";

(() => {
  const WIDTH = 256;
  const HEIGHT = 240;
  const FRAME_MS = 1000 / 60;

  function shader(gl, kind, source) {
    const result = gl.createShader(kind);
    gl.shaderSource(result, source);
    gl.compileShader(result);
    if (!gl.getShaderParameter(result, gl.COMPILE_STATUS)) {
      const message = gl.getShaderInfoLog(result);
      gl.deleteShader(result);
      throw new Error(`WebGL shader error: ${message}`);
    }
    return result;
  }

  class VideoOutput {
    constructor(canvas) {
      this.canvas = canvas;
      this.gl = null;
      this.context = null;
      this.renderer = "Canvas 2D";
      this.hardware = false;
      try {
        this.gl = canvas.getContext("webgl2", { alpha: false, antialias: false, powerPreference: "high-performance" });
        if (this.gl) this.initializeWebGL();
      } catch (error) {
        this.gl = null;
        console.warn("WebGL renderer unavailable; using Canvas 2D.", error);
      }
      if (!this.gl) {
        this.context = canvas.getContext("2d", { alpha: false });
        if (!this.context) throw new Error("This browser cannot create a canvas renderer.");
        this.context.imageSmoothingEnabled = false;
      }
    }

    initializeWebGL() {
      const gl = this.gl;
      const program = gl.createProgram();
      gl.attachShader(program, shader(gl, gl.VERTEX_SHADER, `#version 300 es
        in vec2 position; in vec2 texcoord; out vec2 uv;
        void main(){ uv=texcoord; gl_Position=vec4(position,0.0,1.0); }`));
      gl.attachShader(program, shader(gl, gl.FRAGMENT_SHADER, `#version 300 es
        precision mediump float; in vec2 uv; uniform sampler2D frameTexture; out vec4 color;
        void main(){ color=texture(frameTexture,vec2(uv.x,1.0-uv.y)); }`));
      gl.linkProgram(program);
      if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error("WebGL could not link the frame renderer.");
      gl.useProgram(program);
      const vertices = new Float32Array([
        -1, -1, 0, 1, 1, -1, 1, 1, -1, 1, 0, 0,
        -1, 1, 0, 0, 1, -1, 1, 1, 1, 1, 1, 0,
      ]);
      const buffer = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
      gl.bufferData(gl.ARRAY_BUFFER, vertices, gl.STATIC_DRAW);
      const stride = 4 * Float32Array.BYTES_PER_ELEMENT;
      const position = gl.getAttribLocation(program, "position");
      const texcoord = gl.getAttribLocation(program, "texcoord");
      gl.enableVertexAttribArray(position);
      gl.vertexAttribPointer(position, 2, gl.FLOAT, false, stride, 0);
      gl.enableVertexAttribArray(texcoord);
      gl.vertexAttribPointer(texcoord, 2, gl.FLOAT, false, stride, 2 * Float32Array.BYTES_PER_ELEMENT);
      this.texture = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, this.texture);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, WIDTH, HEIGHT, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
      const extension = gl.getExtension("WEBGL_debug_renderer_info");
      const renderer = extension ? gl.getParameter(extension.UNMASKED_RENDERER_WEBGL) : "";
      const software = /swiftshader|llvmpipe|softpipe|software rasterizer/i.test(renderer || "");
      this.renderer = `WebGL 2 · ${renderer || "renderer hidden"}`;
      this.hardware = Boolean(renderer) && !software;
      this.rgba = new Uint8Array(WIDTH * HEIGHT * 4);
    }

    draw(frame) {
      if (this.gl) {
        for (let index = 0; index < frame.length; index += 1) {
          const pixel = frame[index] >>> 0;
          const offset = index * 4;
          this.rgba[offset] = pixel >>> 16 & 255;
          this.rgba[offset + 1] = pixel >>> 8 & 255;
          this.rgba[offset + 2] = pixel & 255;
          this.rgba[offset + 3] = 255;
        }
        const gl = this.gl;
        gl.viewport(0, 0, this.canvas.width, this.canvas.height);
        gl.bindTexture(gl.TEXTURE_2D, this.texture);
        gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, WIDTH, HEIGHT, gl.RGBA, gl.UNSIGNED_BYTE, this.rgba);
        gl.drawArrays(gl.TRIANGLES, 0, 6);
        return;
      }
      const image = this.context.createImageData(WIDTH, HEIGHT);
      for (let index = 0; index < frame.length; index += 1) {
        const pixel = frame[index] >>> 0;
        const offset = index * 4;
        image.data[offset] = pixel >>> 16 & 255;
        image.data[offset + 1] = pixel >>> 8 & 255;
        image.data[offset + 2] = pixel & 255;
        image.data[offset + 3] = 255;
      }
      this.context.putImageData(image, 0, 0);
    }
  }

  class AudioOutput {
    constructor() {
      const Context = window.AudioContext || window.webkitAudioContext;
      this.context = Context ? new Context() : null;
      this.samplesLeft = new Float32Array(16384);
      this.samplesRight = new Float32Array(16384);
      this.readIndex = 0;
      this.writeIndex = 0;
      this.gain = null;
      if (this.context) {
        this.processor = this.context.createScriptProcessor(2048, 0, 2);
        this.gain = this.context.createGain();
        this.processor.onaudioprocess = (event) => {
          const left = event.outputBuffer.getChannelData(0);
          const right = event.outputBuffer.getChannelData(1);
          for (let index = 0; index < left.length; index += 1) {
            if (this.readIndex !== this.writeIndex) {
              left[index] = this.samplesLeft[this.readIndex];
              right[index] = this.samplesRight[this.readIndex];
              this.readIndex = (this.readIndex + 1) % this.samplesLeft.length;
            } else {
              left[index] = 0;
              right[index] = 0;
            }
          }
        };
        this.processor.connect(this.gain);
        this.gain.connect(this.context.destination);
      }
    }

    push(left, right) {
      if (!this.context) return;
      const next = (this.writeIndex + 1) % this.samplesLeft.length;
      if (next === this.readIndex) this.readIndex = (this.readIndex + 1) % this.samplesLeft.length;
      this.samplesLeft[this.writeIndex] = left;
      this.samplesRight[this.writeIndex] = right;
      this.writeIndex = next;
    }

    async resume() {
      if (this.context?.state === "suspended") await this.context.resume();
    }

    setVolume(value) {
      if (this.gain && this.context) this.gain.gain.setTargetAtTime(value, this.context.currentTime, 0.02);
    }

    close() {
      this.processor?.disconnect();
      this.gain?.disconnect();
      this.context?.close().catch(() => {});
    }
  }

  class NESPlayer {
    constructor(canvas, callbacks = {}) {
      this.canvas = canvas;
      this.callbacks = callbacks;
      this.video = new VideoOutput(canvas);
      this.audio = new AudioOutput();
      this.nes = null;
      this.rom = null;
      this.running = false;
      this.paused = false;
      this.frameRequest = 0;
      this.lastFrame = 0;
      this.accumulator = 0;
      this.sramDirty = false;
    }

    async start(romBytes, save = null, volume = 0.35) {
      this.stopLoop();
      this.rom = new Uint8Array(romBytes);
      this.sramDirty = false;
      this.audio.setVolume(volume);
      try { await this.audio.resume(); } catch (error) {
        this.callbacks.onAudioBlocked?.(error);
        console.info("Audio is waiting for a browser gesture; video emulation will continue.");
      }
      this.nes = new window.jsnes.NES({
        onFrame: (frame) => this.video.draw(frame),
        onAudioSample: (left, right) => this.audio.push(left, right),
        onBatteryRamWrite: () => { this.sramDirty = true; },
      });
      this.nes.loadROM(this.rom);
      if (save?.state) {
        this.nes.fromJSON(save.state);
        this.restoreSram(save.sram);
      }
      this.paused = false;
      this.running = true;
      this.lastFrame = performance.now();
      this.accumulator = 0;
      this.drawLoop(this.lastFrame);
      this.callbacks.onStatus?.(this.video);
    }

    restoreSram(encoded) {
      if (typeof encoded !== "string" || !encoded || !this.nes?.cpu?.mem) return;
      try {
        const raw = Uint8Array.from(atob(encoded), (character) => character.charCodeAt(0));
        const count = Math.min(raw.length, 0x2000);
        for (let index = 0; index < count; index += 1) this.nes.cpu.mem[0x6000 + index] = raw[index];
        this.sramDirty = false;
      } catch (error) {
        console.warn("Could not restore NES battery RAM.", error);
      }
    }

    readSram() {
      if (!this.nes?.cpu?.mem) return "";
      const data = this.nes.cpu.mem.slice(0x6000, 0x8000);
      let binary = "";
      for (let index = 0; index < data.length; index += 0x800) {
        binary += String.fromCharCode(...data.slice(index, index + 0x800));
      }
      return btoa(binary);
    }

    saveState() {
      if (!this.nes) throw new Error("Start a game before saving.");
      return { state: this.nes.toJSON(), sram: this.readSram() };
    }

    async loadState(save) {
      if (!this.nes || !save?.state) throw new Error("No save state is available for this game.");
      this.nes.fromJSON(save.state);
      this.restoreSram(save.sram);
      this.paused = false;
      if (!this.running) {
        this.running = true;
        this.lastFrame = performance.now();
        this.drawLoop(this.lastFrame);
      }
    }

    drawLoop(now) {
      if (!this.running || this.paused) return;
      this.accumulator += Math.min(100, now - this.lastFrame);
      this.lastFrame = now;
      let frames = 0;
      while (this.accumulator >= FRAME_MS && frames < 4) {
        this.nes.frame();
        this.accumulator -= FRAME_MS;
        frames += 1;
      }
      if (frames === 4 && this.accumulator >= FRAME_MS) this.accumulator = 0;
      this.frameRequest = requestAnimationFrame((time) => this.drawLoop(time));
    }

    pause() {
      this.paused = !this.paused;
      if (this.paused) this.stopLoop();
      else {
        this.lastFrame = performance.now();
        this.accumulator = 0;
        this.drawLoop(this.lastFrame);
      }
      return this.paused;
    }

    stopLoop() {
      if (this.frameRequest) cancelAnimationFrame(this.frameRequest);
      this.frameRequest = 0;
    }

    async restart() {
      if (!this.rom) return;
      const rom = this.rom;
      this.stopLoop();
      this.nes = null;
      await this.start(rom, null);
    }

    stop() {
      this.running = false;
      this.stopLoop();
      this.audio.close();
      this.nes = null;
      this.rom = null;
    }

    get renderer() {
      return { name: this.video.renderer, hardware: this.video.hardware };
    }
  }

  window.NESPlayer = NESPlayer;
})();