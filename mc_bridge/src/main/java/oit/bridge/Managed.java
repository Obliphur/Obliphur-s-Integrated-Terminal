package oit.bridge;

import java.io.IOException;
import java.nio.file.*;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.locks.LockSupport;
import java.util.function.BiConsumer;
import java.util.function.Supplier;
import net.minecraft.block.Blocks;
import net.minecraft.client.MinecraftClient;
import net.minecraft.client.option.KeyBinding;
import net.minecraft.server.MinecraftServer;
import net.minecraft.util.WorldSavePath;
import net.minecraft.util.math.BlockPos;
import org.lwjgl.glfw.GLFW;
import org.lwjgl.glfw.GLFWNativeWin32;

/** Knot 侧。不依赖父加载器中的自定义类标识，也不在后台线程访问 GLFW。 */
public final class Managed {
    private static final Supplier<long[]> POLL;
    private static final BiConsumer<String, Long> SEND;
    private static final AtomicBoolean terminal = new AtomicBoolean();
    private static volatile MinecraftServer owner;
    private static volatile boolean flushed;
    private static boolean visible, ready, stopping;
    private static long window, lastFrame, opened;

    static {
        try {
            Class<?> entry = Class.forName("oit.bridge.Bootstrap", false, ClassLoader.getSystemClassLoader());
            Object[] ends = (Object[]) entry.getMethod("endpoints").invoke(null);
            POLL = cast(ends[0]);
            SEND = cast(ends[1]);
        } catch (ReflectiveOperationException e) {
            throw new IllegalStateException("必须由受管启动器加载");
        }
    }

    private Managed() { }
    @SuppressWarnings("unchecked") private static <T> T cast(Object value) { return (T) value; }

    public static void opened(long handle) {
        if (window != 0 || handle == 0) throw new IllegalStateException("受管窗口无效");
        GLFW.glfwHideWindow(handle);
        long hwnd = GLFWNativeWin32.glfwGetWin32Window(handle);
        if (hwnd == 0) throw new IllegalStateException("未取得受管窗口句柄");
        window = handle;
        opened = System.nanoTime();
        SEND.accept("window_ready", hwnd);
    }

    public static boolean focused() {
        return visible && window != 0 && GLFW.glfwGetWindowAttrib(window, GLFW.GLFW_FOCUSED) == GLFW.GLFW_TRUE
                && GLFW.glfwGetWindowAttrib(window, GLFW.GLFW_VISIBLE) == GLFW.GLFW_TRUE;
    }

    public static void release(MinecraftClient client) {
        KeyBinding.unpressAll();
        if (client.mouse != null && client.mouse.isCursorLocked()) client.mouse.unlockCursor();
    }

    public static void frame(MinecraftClient client) {
        if (window == 0 || stopping) return;
        long[] command = POLL.get();
        if (command != null && command.length == 0 || terminal.get()) {
            stop(client);
            return;
        }
        if (command != null) {
            visible = command[1] != 0;
            // 只有宿主能在确认子窗归属后显示、定位及缩放 HWND。绝不主动弹出顶层窗。
            if (!visible) release(client);
            // 0 仅为断链时的本地隐藏通知，不是来自宿主的请求。
            if (command[0] > 0) SEND.accept("viewport_applied", command[0]);
        }
        client.options.pauseOnLostFocus = false;
        if (!focused()) {
            release(client);
            // 不改玩家帧率选项。后台仍泵事件、处理退出和进行世界加载。
            long interval = ready ? 100_000_000L : 33_333_333L;
            long wait = lastFrame + interval - System.nanoTime();
            if (wait > 0 && wait <= interval) LockSupport.parkNanos(wait);
        }
        lastFrame = System.nanoTime();
        if (!ready) {
            if (owner != null && owner == client.getServer() && client.world != null && client.player != null
                    && client.currentScreen == null && client.getOverlay() == null) {
                ready = true;
                SEND.accept("world_ready", 0L);
            } else if (lastFrame - opened > 180_000_000_000L) {
                finish(false);
                stop(client);
            }
        } else if (client.world == null || client.getServer() != owner) {
            stop(client);
        }
    }

    private static void stop(MinecraftClient client) {
        stopping = true;
        visible = false;
        release(client);
        GLFW.glfwHideWindow(window);
        client.scheduleStop();
    }

    // 仅在集成服务器线程、玩家加入前设置一次落脚点，重进时不重铺玩家改动。
    public static void prepareWorld(MinecraftServer server) {
        Path root = server.getSavePath(WorldSavePath.ROOT).toAbsolutePath().normalize();
        Path expected = MinecraftClient.getInstance().runDirectory.toPath().toAbsolutePath().normalize()
                .resolve("saves").resolve(VoidSave.NAME);
        try {
            if (owner != null || !root.equals(expected) || !root.toRealPath().equals(expected)
                    || !Files.isRegularFile(root.resolve(".oit-world"), LinkOption.NOFOLLOW_LINKS))
                throw new IOException();
            Path marker = root.resolve(".oit-platform");
            if (!Files.exists(marker, LinkOption.NOFOLLOW_LINKS)) {
                var world = server.getOverworld();
                for (int x = -5; x <= 5; x++) {
                    for (int z = -5; z <= 5; z++) {
                        var pos = new BlockPos(x, 64, z);
                        if (world.getBlockState(pos).isAir()) {
                            var block = x == 0 && z == 0 ? Blocks.SEA_LANTERN : Blocks.SMOOTH_QUARTZ;
                            world.setBlockState(pos, block.getDefaultState(), 2);
                        }
                    }
                }
                if (world.getBlockState(new BlockPos(0, 64, 0)).isAir() || !server.save(true, true, true))
                    throw new IOException();
                Files.createFile(marker);
            } else if (!Files.isRegularFile(marker, LinkOption.NOFOLLOW_LINKS)) throw new IOException();
            owner = server;
        } catch (IOException | RuntimeException e) {
            finish(false);
            throw new IllegalStateException("受管存档初始化失败");
        }
    }

    public static void saved(MinecraftServer server, boolean success) {
        if (server == owner) flushed = success;
    }

    public static void shutdown(MinecraftServer server) {
        finish(server == owner && flushed);
    }

    public static void finish(boolean success) {
        if (terminal.compareAndSet(false, true)) SEND.accept(success ? "save_complete" : "error", 0L);
    }
}
