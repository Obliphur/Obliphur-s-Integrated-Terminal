package oit.bridge;

import java.io.*;
import java.nio.file.*;
import java.util.zip.GZIPOutputStream;
import static java.nio.file.LinkOption.NOFOLLOW_LINKS;

/** 仅在首次启动时写入自有世界。后续 level.dat、区块及玩家数据均由原版维护。 */
final class VoidSave {
    static final String NAME = "OIT-Void-v1";
    private static final String OWNER = "oit:managed-void:1\n";
    private static final int VERSION = 3955; // 1.21.1
    private final DataOutputStream out;

    private VoidSave(DataOutputStream out) { this.out = out; }

    private static void directory(Path dir) throws IOException {
        if (!Files.exists(dir, NOFOLLOW_LINKS)) Files.createDirectory(dir);
        if (!Files.isDirectory(dir, NOFOLLOW_LINKS) || !dir.toRealPath().equals(dir.toAbsolutePath().normalize()))
            throw Protocol.malformed();
    }

    static void prepare(Path game) throws IOException {
        directory(game);
        Path saves = game.resolve("saves");
        directory(saves);
        Path world = saves.resolve(NAME);
        Path marker = world.resolve(".oit-world");
        Path level = world.resolve("level.dat");
        if (Files.exists(world, NOFOLLOW_LINKS)) {
            directory(world);
            if (!Files.isRegularFile(marker, NOFOLLOW_LINKS) || Files.size(marker) != OWNER.length()
                    || !Files.readString(marker).equals(OWNER) || !Files.isRegularFile(level, NOFOLLOW_LINKS)
                    || Files.size(level) == 0) throw Protocol.malformed();
        } else {
            // 在同一文件系统装配，任何失败都不覆盖已存在或损坏的存档。
            Path staging = Files.createTempDirectory(saves, ".oit-new-");
            try {
                Files.writeString(staging.resolve(".oit-world"), OWNER, StandardOpenOption.CREATE_NEW);
                try (var stream = Files.newOutputStream(staging.resolve("level.dat"), StandardOpenOption.CREATE_NEW)) {
                    encode(stream);
                }
                Files.move(staging, world);
            } finally {
                Files.deleteIfExists(staging.resolve("level.dat"));
                Files.deleteIfExists(staging.resolve(".oit-world"));
                Files.deleteIfExists(staging);
            }
        }
        Path options = game.resolve("options.txt");
        if (!Files.exists(options, NOFOLLOW_LINKS)) {
            Files.writeString(options, "version:" + VERSION + "\nonboardAccessibility:false\nfullscreen:false\n"
                    + "pauseOnLostFocus:false\ntutorialStep:none\n", StandardOpenOption.CREATE_NEW);
        } else if (!Files.isRegularFile(options, NOFOLLOW_LINKS)) throw Protocol.malformed();
    }

    static void encode(OutputStream stream) throws IOException {
        try (var data = new DataOutputStream(new GZIPOutputStream(stream))) {
            new VoidSave(data).write();
        }
    }

    private void tag(int kind, String key) throws IOException { out.writeByte(kind); out.writeUTF(key); }
    private void begin(String key) throws IOException { tag(10, key); }
    private void end() throws IOException { out.writeByte(0); }
    private void flag(String key, int value) throws IOException { tag(1, key); out.writeByte(value); }
    private void integer(String key, int value) throws IOException { tag(3, key); out.writeInt(value); }
    private void big(String key, long value) throws IOException { tag(4, key); out.writeLong(value); }
    private void text(String key, String value) throws IOException { tag(8, key); out.writeUTF(value); }
    private void list(String key, int type, int count) throws IOException {
        tag(9, key); out.writeByte(type); out.writeInt(count);
    }

    private void write() throws IOException {
        begin(""); begin("Data");
        integer("DataVersion", VERSION); integer("version", 19133);
        begin("Version");
        text("Name", "1.21.1"); integer("Id", VERSION); flag("Snapshot", 0); text("Series", "main");
        end();
        text("LevelName", NAME); big("LastPlayed", System.currentTimeMillis());
        flag("initialized", 1); flag("Difficulty", 0); flag("hardcore", 0); flag("allowCommands", 0);
        integer("GameType", 1); integer("SpawnX", 0); integer("SpawnY", 65); integer("SpawnZ", 0);
        big("Time", 6000); big("DayTime", 6000);
        begin("GameRules");
        text("spawnRadius", "0"); text("doMobSpawning", "false"); text("doDaylightCycle", "false");
        text("doWeatherCycle", "false"); text("doTraderSpawning", "false"); end();
        begin("DataPacks"); list("Enabled", 8, 1); out.writeUTF("vanilla"); list("Disabled", 8, 0); end();
        list("enabled_features", 8, 1); out.writeUTF("minecraft:vanilla");
        begin("WorldGenSettings");
        big("seed", 0x4f4954L); flag("generate_features", 0); flag("bonus_chest", 0);
        begin("dimensions");
        begin("minecraft:overworld"); text("type", "minecraft:overworld");
        begin("generator"); text("type", "minecraft:flat"); begin("settings");
        text("biome", "minecraft:the_void"); flag("lakes", 0); flag("features", 0);
        list("structure_overrides", 8, 0);
        list("layers", 10, 1); integer("height", 1); text("block", "minecraft:air"); end();
        end(); end(); end();
        dimension("the_nether", "nether", "nether");
        dimension("the_end", "end", "the_end");
        end(); end(); end(); end();
    }

    private void dimension(String name, String settings, String source) throws IOException {
        begin("minecraft:" + name); text("type", "minecraft:" + name);
        begin("generator"); text("type", "minecraft:noise"); text("settings", "minecraft:" + settings);
        begin("biome_source");
        if (source.equals("nether")) {
            text("type", "minecraft:multi_noise"); text("preset", "minecraft:nether");
        } else text("type", "minecraft:the_end");
        end(); end(); end();
    }
}
