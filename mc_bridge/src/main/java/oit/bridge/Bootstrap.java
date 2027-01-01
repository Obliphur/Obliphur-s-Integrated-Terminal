package oit.bridge;

import com.google.gson.JsonObject;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;
import java.util.function.BiConsumer;
import java.util.function.Supplier;

/** 唯一进程入口。父加载器负责一次性输入和回环连接，不把会话放进系统属性。 */
public final class Bootstrap {
    private static volatile Protocol link;

    // Knot 和应用加载器可能分别定义同名类；跨边界只交换 JDK 类型。
    public static Object[] endpoints() {
        Protocol p = Objects.requireNonNull(link);
        return new Object[]{(Supplier<long[]>) p::poll, (BiConsumer<String, Long>) p::post};
    }

    static Map<String,String> options(String[] args) throws IOException {
        Map<String,String> m = new HashMap<>();
        if (args.length % 2 != 0) throw Protocol.malformed();
        for (int i = 0; i < args.length; i += 2) {
            String key = args[i];
            if (!Set.of("--gameDir", "--assetsDir", "--assetIndex", "--version").contains(key)
                    || m.put(key, args[i + 1]) != null) throw Protocol.malformed();
        }
        for (String key : List.of("--gameDir", "--assetsDir")) {
            Path dir = Path.of(m.getOrDefault(key, ""));
            if (!dir.isAbsolute() || !Files.isDirectory(dir) || Files.isSymbolicLink(dir)) throw Protocol.malformed();
        }
        if (!m.getOrDefault("--assetIndex", "").matches("[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,63}")
                || !m.getOrDefault("--version", "1.21.1").equals("1.21.1")) throw Protocol.malformed();
        return m;
    }

    static String[] launchArgs(Map<String,String> m, JsonObject cfg) throws IOException {
        JsonObject profile = cfg.getAsJsonObject("profile");
        String name = Protocol.text(profile, "name", 16);
        String uuid = Protocol.text(profile, "id", 36);
        String token = Protocol.text(profile, "accessToken", 16384);
        if (!name.matches("[A-Za-z0-9_]{1,16}") || !uuid.matches("(?i)([0-9a-f]{32}|[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12})")
                || token.startsWith("-") || token.chars().anyMatch(Character::isWhitespace)) throw Protocol.malformed();
        return new String[]{"--gameDir", m.get("--gameDir"), "--assetsDir", m.get("--assetsDir"),
                "--assetIndex", m.get("--assetIndex"), "--version", "1.21.1", "--userType", "msa",
                "--username", name, "--uuid", uuid.replace("-", ""), "--accessToken", token,
                "--disableMultiplayer", "--disableChat", "--quickPlaySingleplayer", VoidSave.NAME};
    }

    private static void run(String[] args) throws Exception {
        var opts = options(args);
        JsonObject cfg;
        try (var input = System.in) { cfg = Protocol.line(input, 32768); }
        String[] game = launchArgs(opts, cfg);
        cfg.remove("profile");
        try (Protocol channel = new Protocol(cfg)) {
            cfg.remove("secret");
            link = channel;
            try {
                VoidSave.prepare(Path.of(opts.get("--gameDir")));
                // 不派生第二个进程，不打印异常链（解析异常可能包含令牌）。
                Class.forName("net.fabricmc.loader.impl.launch.knot.KnotClient")
                        .getMethod("main", String[].class).invoke(null, (Object) game);
            } catch (Exception | LinkageError e) {
                channel.post("error", 0);
                throw e;
            } finally { link = null; }
        } finally { Arrays.fill(game, null); }
    }

    public static void main(String[] args) {
        try { run(args); }
        catch (Throwable ignored) {
            System.err.println("OIT 受管客户端启动失败");
            System.exit(1);
        }
    }
}
