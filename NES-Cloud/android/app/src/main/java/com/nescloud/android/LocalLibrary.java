package com.nescloud.android;

import android.content.Context;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;
import org.json.JSONObject;

/** On-device ROM and save storage. Nothing is uploaded to a server. */
public final class LocalLibrary {
    private static final int MAX_ARCHIVE_BYTES = 64 * 1024 * 1024;
    private static final int MAX_ROM_BYTES = 32 * 1024 * 1024;
    private final File romDirectory;
    private final File saveDirectory;

    public static final class Game {
        public final String id;
        public final String title;
        public final long bytes;
        Game(String id, String title, long bytes) {
            this.id = id; this.title = title; this.bytes = bytes;
        }
    }

    public LocalLibrary(Context context) {
        romDirectory = new File(context.getFilesDir(), "roms");
        saveDirectory = new File(context.getFilesDir(), "saves");
        romDirectory.mkdirs();
        saveDirectory.mkdirs();
    }

    public synchronized List<Game> importStream(InputStream input, String filename) throws IOException {
        byte[] source = readLimited(input, MAX_ARCHIVE_BYTES);
        String lower = filename == null ? "" : filename.toLowerCase(Locale.ROOT);
        List<Game> imported = new ArrayList<>();
        if (lower.endsWith(".zip") || isZip(source)) {
            try (ZipInputStream zip = new ZipInputStream(new ByteArrayInputStream(source))) {
                ZipEntry entry;
                int total = 0;
                while ((entry = zip.getNextEntry()) != null) {
                    if (entry.isDirectory() || !entry.getName().toLowerCase(Locale.ROOT).endsWith(".nes")) continue;
                    byte[] rom = readLimited(zip, MAX_ROM_BYTES);
                    total += rom.length;
                    if (total > MAX_ARCHIVE_BYTES) throw new IOException("ZIP contains too much ROM data.");
                    if (isValidRom(rom)) imported.add(store(rom, safeTitle(entry.getName())));
                }
            }
        } else if (isValidRom(source)) {
            imported.add(store(source, safeTitle(filename)));
        } else {
            throw new IOException("This file is not a valid iNES ROM or a ZIP containing .nes games.");
        }
        if (imported.isEmpty()) throw new IOException("No valid .nes games were found in that file.");
        return imported;
    }

    public synchronized List<Game> listGames() {
        File[] files = romDirectory.listFiles((dir, name) -> name.endsWith(".nes"));
        List<Game> games = new ArrayList<>();
        if (files != null) for (File file : files) {
            String id = file.getName().substring(0, file.getName().length() - 4);
            String title = id;
            File meta = new File(romDirectory, id + ".json");
            if (meta.isFile()) {
                try (FileInputStream in = new FileInputStream(meta)) {
                    title = new String(readLimited(in, 16 * 1024), StandardCharsets.UTF_8);
                } catch (Exception ignored) { }
            }
            games.add(new Game(id, title, file.length()));
        }
        Collections.sort(games, Comparator.comparing((Game g) -> g.title.toLowerCase(Locale.ROOT)));
        return games;
    }

    public synchronized String getRomBase64(String id) throws IOException {
        return android.util.Base64.encodeToString(readRom(id), android.util.Base64.NO_WRAP);
    }

    public synchronized String getSaveJson(String id) {
        File file = saveFile(id);
        if (!file.isFile()) return "";
        try (FileInputStream in = new FileInputStream(file)) {
            return new String(readLimited(in, 4 * 1024 * 1024), StandardCharsets.UTF_8);
        } catch (Exception ignored) { return ""; }
    }

    public synchronized void saveState(String id, String json) throws IOException {
        if (!validId(id)) throw new IOException("Invalid game identifier.");
        if (json == null || json.isEmpty() || json.length() > 4 * 1024 * 1024) throw new IOException("Save state is empty or too large.");
        JSONObject parsed;
        try { parsed = new JSONObject(json); }
        catch (Exception e) { throw new IOException("Save data is not valid JSON.", e); }
        if (!parsed.has("state") || !(parsed.opt("state") instanceof JSONObject)) throw new IOException("Save data does not contain an emulator state.");
        File target = saveFile(id);
        File temporary = new File(saveDirectory, id + ".tmp");
        try (FileOutputStream out = new FileOutputStream(temporary)) {
            out.write(json.getBytes(StandardCharsets.UTF_8));
            out.getFD().sync();
        }
        if (!temporary.renameTo(target)) {
            try (FileInputStream in = new FileInputStream(temporary); FileOutputStream out = new FileOutputStream(target)) {
                byte[] buffer = new byte[8192]; int count;
                while ((count = in.read(buffer)) != -1) out.write(buffer, 0, count);
            }
            temporary.delete();
        }
    }

    private byte[] readRom(String id) throws IOException {
        if (!validId(id)) throw new IOException("Invalid game identifier.");
        File file = new File(romDirectory, id + ".nes");
        if (!file.isFile()) throw new IOException("Game not found.");
        try (FileInputStream in = new FileInputStream(file)) { return readLimited(in, MAX_ROM_BYTES); }
    }

    private Game store(byte[] rom, String title) throws IOException {
        String id = UUID.randomUUID().toString().replace("-", "");
        try (FileOutputStream out = new FileOutputStream(new File(romDirectory, id + ".nes"))) {
            out.write(rom); out.getFD().sync();
        }
        try (FileOutputStream out = new FileOutputStream(new File(romDirectory, id + ".json"))) {
            out.write(title.getBytes(StandardCharsets.UTF_8));
        }
        return new Game(id, title, rom.length);
    }

    private File saveFile(String id) { return new File(saveDirectory, id + ".json"); }
    private static boolean validId(String id) { return id != null && id.matches("[a-f0-9]{32}"); }
    private static boolean isZip(byte[] b) { return b.length >= 4 && b[0] == 'P' && b[1] == 'K' && (b[2] == 3 || b[2] == 5 || b[2] == 7); }
    private static boolean isValidRom(byte[] rom) {
        if (rom == null || rom.length > MAX_ROM_BYTES || rom.length < 16 || rom[0] != 'N' || rom[1] != 'E' || rom[2] != 'S' || rom[3] != 0x1a) return false;
        int prg = rom[4] & 0xff, chr = rom[5] & 0xff;
        if (prg == 0) return false;
        long expected = 16L + prg * 16384L + chr * 8192L;
        if ((rom[6] & 0x04) != 0) expected += 512;
        return expected <= rom.length && expected <= MAX_ROM_BYTES;
    }
    private static String safeTitle(String name) {
        if (name == null || name.isEmpty()) return "Untitled game";
        String base = new File(name.replace('\\', '/')).getName();
        int dot = base.lastIndexOf('.');
        if (dot > 0) base = base.substring(0, dot);
        base = base.replaceAll("[^A-Za-z0-9 _().-]", "_").trim();
        return base.isEmpty() ? "Untitled game" : base.substring(0, Math.min(base.length(), 80));
    }
    private static byte[] readLimited(InputStream in, int limit) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buffer = new byte[8192]; int count; int total = 0;
        while ((count = in.read(buffer)) != -1) {
            total += count;
            if (total > limit) throw new IOException("File exceeds the " + (limit / 1024 / 1024) + " MiB size limit.");
            out.write(buffer, 0, count);
        }
        return out.toByteArray();
    }
}
