package oit.bridge;

import com.google.gson.JsonObject;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.GZIPInputStream;

/** 只用合成输入、内存 NBT、临时测试目录与回环套接字，不启动游戏。 */
public final class ProtocolCheck {
    private static void require(boolean test) {
        if (!test) throw new AssertionError();
    }

    @FunctionalInterface interface Check { void run() throws Exception; }
    private static void reject(Check action) throws Exception {
        try { action.run(); } catch (IOException | IllegalStateException | NumberFormatException expected) { return; }
        throw new AssertionError("未拒绝错误输入");
    }

    private static JsonObject parse(String text) throws IOException {
        return Protocol.line(new ByteArrayInputStream(text.getBytes(StandardCharsets.UTF_8)), 4096);
    }

    private static JsonObject config(int port) throws IOException {
        return parse("{\"session\":\"sample\",\"secret\":\"synthetic\",\"port\":" + port
                + ",\"profile\":{\"name\":\"Tester\",\"id\":\"0123456789abcdef0123456789abcdef\","
                + "\"accessToken\":\"dummy-only\"}}\n");
    }

    private static long[] await(Protocol channel) throws InterruptedException {
        for (int i = 0; i < 300; i++) {
            var command = channel.poll();
            if (command != null) return command;
            Thread.sleep(10);
        }
        throw new AssertionError("回环等待超时");
    }

    private static void send(Socket peer, int id, String session, String type) throws IOException {
        var command = new JsonObject();
        command.addProperty("v", 1);
        command.addProperty("session", session);
        command.addProperty("id", id);
        command.addProperty("type", type);
        if (type.equals("viewport")) {
            command.addProperty("visible", true);
            command.addProperty("width", 640);
            command.addProperty("height", 360);
        }
        peer.getOutputStream().write((command + "\n").getBytes(StandardCharsets.UTF_8));
    }

    private static void runLink(String mode) throws Exception {
        try (var server = new ServerSocket(0, 1, InetAddress.getByAddress(new byte[]{127,0,0,1}));
             var channel = new Protocol(config(server.getLocalPort())); var peer = server.accept()) {
            peer.setSoTimeout(4000);
            var in = peer.getInputStream();
            JsonObject hello = Protocol.line(in, 4096);
            require(hello.get("type").getAsString().equals("hello") && hello.get("id").getAsLong() == 1
                    && hello.get("secret").getAsString().equals("synthetic")
                    && hello.get("pid").getAsLong() == ProcessHandle.current().pid()
                    && !hello.toString().contains("dummy-only"));
            send(peer, 1, "sample", "viewport");
            require(Arrays.equals(await(channel), new long[]{1, 1, 640, 360}));
            if (mode.equals("repeat")) send(peer, 1, "sample", "viewport");
            else if (mode.equals("session")) send(peer, 2, "another", "viewport");
            else if (mode.equals("disconnect")) peer.shutdownOutput();
            else {
                channel.post("window_ready", 12345);
                channel.post("viewport_applied", 1);
                channel.post("world_ready", 0);
                send(peer, 2, "sample", "save_exit");
            }
            require(await(channel).length == 0);
            if (!mode.equals("save")) {
                require(in.read() == -1);
                return;
            }
            channel.post("save_complete", 0);
            long id = 1;
            for (String expected : List.of("window_ready", "viewport_applied", "world_ready", "save_complete")) {
                JsonObject msg;
                do {
                    msg = Protocol.line(in, 4096);
                    require(msg.get("id").getAsLong() == ++id && msg.get("v").getAsLong() == 1
                            && msg.get("session").getAsString().equals("sample")
                            && !msg.has("secret") && !msg.toString().contains("dummy-only"));
                } while (msg.get("type").getAsString().equals("heartbeat"));
                require(msg.get("type").getAsString().equals(expected));
                if (expected.equals("window_ready")) require(msg.get("hwnd").getAsLong() == 12345);
                if (expected.equals("viewport_applied")) require(msg.get("request_id").getAsLong() == 1);
            }
            require(in.read() == -1);
        }
    }

    // 独立解析本工程写出的 NBT 子集，检查层级闭合与关键字段，不调用原版代码。
    private static Object nbt(DataInputStream in, int type) throws IOException {
        return switch (type) {
            case 1 -> in.readByte();
            case 3 -> in.readInt();
            case 4 -> in.readLong();
            case 8 -> in.readUTF();
            case 9 -> {
                int child = in.readUnsignedByte(), count = in.readInt();
                List<Object> items = new ArrayList<>();
                for (int i = 0; i < count; i++) items.add(nbt(in, child));
                yield items;
            }
            case 10 -> {
                Map<String,Object> compound = new HashMap<>();
                int child;
                while ((child = in.readUnsignedByte()) != 0)
                    require(compound.put(in.readUTF(), nbt(in, child)) == null);
                yield compound;
            }
            default -> throw new IOException("不支持的 NBT 类型");
        };
    }

    private static Map<?,?> sub(Map<?,?> root, String... keys) {
        for (String key : keys) root = (Map<?,?>) Objects.requireNonNull(root.get(key));
        return root;
    }

    private static void world() throws Exception {
        Path scratch = Path.of("build").toAbsolutePath().normalize();
        Files.createDirectories(scratch);
        Path game = Files.createTempDirectory(scratch, "oit-test-").toRealPath();
        Path saves = game.resolve("saves"), world = saves.resolve(VoidSave.NAME);
        Path level = world.resolve("level.dat"), marker = world.resolve(".oit-world");
        try {
            String[] args = {"--gameDir", game.toString(), "--assetsDir", game.toString(), "--assetIndex", "17"};
            var launch = Arrays.asList(Bootstrap.launchArgs(Bootstrap.options(args), config(1)));
            require(launch.containsAll(List.of("--username", "Tester", "--accessToken", "dummy-only",
                    "--quickPlaySingleplayer", VoidSave.NAME)) && !launch.contains("synthetic"));
            reject(() -> Bootstrap.options(new String[]{"--accessToken", "dummy-only"}));
            VoidSave.prepare(game);
            try (var in = new DataInputStream(new GZIPInputStream(Files.newInputStream(level)))) {
                require(in.readUnsignedByte() == 10 && in.readUTF().isEmpty());
                var data = sub((Map<?,?>) nbt(in, 10), "Data");
                require(in.read() == -1 && data.get("DataVersion").equals(3955) && data.get("SpawnY").equals(65));
                var dims = sub(data, "WorldGenSettings", "dimensions");
                require(dims.size() == 3);
                var generator = sub(dims, "minecraft:overworld", "generator");
                require(generator.get("type").equals("minecraft:flat"));
                var settings = sub(generator, "settings");
                require(settings.get("biome").equals("minecraft:the_void")
                        && settings.get("layers").equals(List.of(Map.of("height", 1, "block", "minecraft:air"))));
            }
            Files.writeString(level, "synthetic-player-changes");
            VoidSave.prepare(game);
            require(Files.readString(level).equals("synthetic-player-changes"));
            Files.delete(marker);
            reject(() -> VoidSave.prepare(game));
            require(Files.readString(level).equals("synthetic-player-changes"));
        } finally {
            for (var p : List.of(marker, level, world, saves, game.resolve("options.txt"), game)) Files.deleteIfExists(p);
        }
    }

    private static void reconnectAfterWorld() throws Exception {
        try (var server = new ServerSocket(0, 2, InetAddress.getByAddress(new byte[]{127,0,0,1}));
             var channel = new Protocol(config(server.getLocalPort()))) {
            server.setSoTimeout(4000);
            long last;
            try (var first = server.accept()) {
                first.setSoTimeout(4000);
                var in = first.getInputStream();
                require(Protocol.line(in,4096).get("type").getAsString().equals("hello"));
                send(first,1,"sample","viewport");
                require(await(channel)[0] == 1);
                channel.post("window_ready",12345);
                channel.post("world_ready",0);
                JsonObject row;
                do { row = Protocol.line(in,4096); } while (!row.get("type").getAsString().equals("world_ready"));
                last = row.get("id").getAsLong();
            }
            try (var next = server.accept()) {
                next.setSoTimeout(4000);
                var in = next.getInputStream();
                var hello = Protocol.line(in,4096);
                require(hello.get("id").getAsLong() > last && hello.get("type").getAsString().equals("hello")
                        && hello.get("secret").getAsString().equals("synthetic")
                        && hello.get("pid").getAsLong() == ProcessHandle.current().pid());
                require(Arrays.equals(await(channel),new long[]{0,0,0,0}));
                send(next,2,"sample","viewport");
                require(await(channel)[0] == 2);
                send(next,3,"sample","save_exit");
                require(await(channel).length == 0);
                channel.post("save_complete",0);
                JsonObject row;
                do { row = Protocol.line(in,4096); } while (row.get("type").getAsString().equals("heartbeat"));
                require(row.get("type").getAsString().equals("save_complete"));
            }
        }
    }

    public static void main(String[] args) throws Exception {
        reconnectAfterWorld();
        reject(() -> parse("{}"));
        reject(() -> parse("{\"x\":1,\"x\":2}\n"));
        reject(() -> parse("{} {}\n"));
        reject(() -> parse("{\"x\":1.5}\n"));
        reject(() -> parse(" ".repeat(4094) + "{}\n"));
        require(parse(" ".repeat(4093) + "{}\n").size() == 0);
        reject(() -> Protocol.line(new ByteArrayInputStream(new byte[]{(byte) 0xff, 10}), 4096));
        world();
        for (String mode : List.of("save", "repeat", "session", "disconnect")) runLink(mode);
        System.out.println("ProtocolCheck OK");
    }
}
