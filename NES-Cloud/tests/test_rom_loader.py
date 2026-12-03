import unittest

from emulator.rom_loader import RomDownloadError, _resolve_public, safe_filename, validate_ines


def homebrew_nrom() -> bytes:
    """Build a tiny original, legally authored NROM used only for engine smoke tests."""
    image = bytearray(16 + 16 * 1024 + 8 * 1024)
    image[:16] = b"NES\x1a" + bytes((1, 1, 0, 0)) + bytes(8)
    prg = 16
    image[prg:prg + 3] = bytes((0x4C, 0x00, 0x80))
    image[prg + 0x3FFA:prg + 0x4000] = bytes((0x00, 0x80, 0x00, 0x80, 0x00, 0x80))
    return bytes(image)


class RomLoaderTests(unittest.TestCase):
    def test_accepts_complete_ines_homebrew(self):
        info = validate_ines(homebrew_nrom())
        self.assertEqual(info["format"], "iNES")
        self.assertEqual(info["prgBytes"], 16 * 1024)
        self.assertEqual(info["chrBytes"], 8 * 1024)
        self.assertEqual(info["mapper"], 0)

    def test_accepts_nes_2_exponent_encoded_rom_sizes(self):
        image = bytearray(homebrew_nrom())
        image[7] = 0x08
        image[4] = 14 << 2
        image[5] = 13 << 2
        image[9] = 0xFF
        info = validate_ines(bytes(image))
        self.assertEqual(info["format"], "NES 2.0")
        self.assertEqual(info["prgBytes"], 16 * 1024)
        self.assertEqual(info["chrBytes"], 8 * 1024)

    def test_rejects_non_rom_and_truncated_rom(self):
        with self.assertRaises(RomDownloadError):
            validate_ines(b"not a rom" * 5000)
        image = bytearray(homebrew_nrom()[:-100])
        with self.assertRaises(RomDownloadError):
            validate_ines(bytes(image))

    def test_rejects_local_and_private_ip_addresses(self):
        for address in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "::1"):
            with self.subTest(address=address), self.assertRaises(RomDownloadError):
                _resolve_public(address, 443)

    def test_safe_filename_is_ascii_and_nes_extension(self):
        self.assertEqual(safe_filename("../../Cool Game?.nes"), "Cool-Game-.nes")
        self.assertEqual(safe_filename("demo"), "demo.nes")


if __name__ == "__main__":
    unittest.main()