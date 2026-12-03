const assert = require("node:assert/strict");
function makeOriginalHomebrewRom() {
  const rom = Buffer.alloc(16 + 16 * 1024 + 8 * 1024);
  Buffer.from([0x4e, 0x45, 0x53, 0x1a, 1, 1, 0, 0]).copy(rom);
  const program = 16;
  rom.set([0x4c, 0x00, 0x80], program);
  rom.set([0x00, 0x80, 0x00, 0x80, 0x00, 0x80], program + 0x3ffa);
  return rom;
}

(async () => {
  const jsnes = await import("jsnes");
  const rom = makeOriginalHomebrewRom();
  let frames = 0;
  let lastFrame = null;
  const machine = new jsnes.NES({
    onFrame(frame) {
      frames += 1;
      lastFrame = frame;
    },
  });
  machine.loadROM(new Uint8Array(rom));
  for (let index = 0; index < 3; index += 1) machine.frame();
  machine.buttonDown(1, jsnes.Controller.BUTTON_A);
  machine.frame();
  machine.buttonUp(1, jsnes.Controller.BUTTON_A);
  assert.ok(frames >= 3, "JSNES should execute and emit video frames");
  assert.equal(lastFrame.length, 256 * 240, "NES output must be a native 256x240 frame");
  machine.cpu.mem[0x6000] = 0x42;
  const state = JSON.parse(JSON.stringify(machine.toJSON()));
  const restored = new jsnes.NES({ onFrame() {} });
  restored.loadROM(new Uint8Array(rom));
  restored.fromJSON(state);
  assert.equal(restored.cpu.mem[0x6000], 0x42, "Battery RAM should survive a state save/restore");
  restored.frame();
  console.log(`JSNES 3.1.0 executed original NROM homebrew: ${frames} frames, save-state restore passed.`);
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});