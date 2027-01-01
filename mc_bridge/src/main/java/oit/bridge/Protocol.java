package oit.bridge;

import com.google.gson.JsonObject;
import com.google.gson.JsonPrimitive;
import com.google.gson.stream.JsonReader;
import java.io.*;
import java.net.*;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicReference;

/** 仅父加载器持有套接字与会话；渲染线程不做网络读写。 */
final class Protocol implements AutoCloseable {
    private volatile Socket socket = new Socket();
    private final String session, secret;
    private final InetSocketAddress address;
    private boolean worldSent;
    private int reconnects;
    private final BlockingQueue<JsonObject> events = new ArrayBlockingQueue<>(64);
    private final AtomicReference<long[]> pending = new AtomicReference<>();
    private final CountDownLatch finished = new CountDownLatch(1);
    private volatile boolean exiting;
    private volatile boolean closed;
    private long sent, received;

    static IOException malformed() { return new IOException("受管输入无效"); }

    static JsonObject line(InputStream in, int limit) throws IOException {
        byte[] buf = new byte[limit];
        for (int n = 0; n < limit; n++) {
            int b = in.read();
            if (b < 0) throw new EOFException();
            if (b != '\n') { buf[n] = (byte) b; continue; }
            var text = StandardCharsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(buf, 0, n));
            try (JsonReader reader = new JsonReader(new StringReader(text.toString()))) {
                var json = object(reader, 0);
                if (reader.peek() != com.google.gson.stream.JsonToken.END_DOCUMENT) throw malformed();
                return json;
            }
        }
        throw malformed();
    }

    private static JsonObject object(JsonReader r, int depth) throws IOException {
        if (depth > 1) throw malformed();
        JsonObject o = new JsonObject();
        r.beginObject();
        while (r.hasNext()) {
            String k = r.nextName();
            if (o.has(k)) throw malformed();
            switch (r.peek()) {
                case BEGIN_OBJECT -> o.add(k, object(r, depth + 1));
                case BOOLEAN -> o.addProperty(k, r.nextBoolean());
                case NUMBER -> o.addProperty(k, Long.parseLong(r.nextString()));
                case STRING -> o.addProperty(k, r.nextString());
                default -> throw malformed();
            }
        }
        r.endObject();
        return o;
    }

    static String text(JsonObject o, String key, int max) throws IOException {
        if (!(o.get(key) instanceof JsonPrimitive p) || !p.isString()) throw malformed();
        String s = p.getAsString();
        if (s.isBlank() || s.length() > max || s.chars().anyMatch(Character::isISOControl)) throw malformed();
        return s;
    }

    private static long number(JsonObject o, String key, long min, long max) throws IOException {
        if (!(o.get(key) instanceof JsonPrimitive p) || !p.isNumber()) throw malformed();
        long n = p.getAsLong();
        if (n < min || n > max) throw malformed();
        return n;
    }

    Protocol(JsonObject cfg) throws IOException {
        session = text(cfg, "session", 256);
        secret = text(cfg, "secret", 512);
        int port = (int) number(cfg, "port", 1, 65535);
        address = new InetSocketAddress(InetAddress.getByAddress(new byte[]{127,0,0,1}), port);
        try {
            connect();
            daemon("oit-tx", this::transmit);
            daemon("oit-rx", this::receive);
        } catch (IOException e) { close(); throw e; }
    }

    private static void daemon(String name, Runnable action) {
        Thread t = new Thread(action, name);
        t.setDaemon(true);
        t.start();
    }

    private JsonObject event(String type) {
        var obj = new JsonObject();
        obj.addProperty("v", 1);
        obj.addProperty("session", session);
        obj.addProperty("type", type);
        return obj;
    }

    private synchronized void connect() throws IOException {
        socket.connect(address, 2000);
        socket.setTcpNoDelay(true);
        JsonObject hello = event("hello");
        hello.addProperty("secret", secret);
        hello.addProperty("pid", ProcessHandle.current().pid());
        write(hello);
    }

    // 仅就绪后的传输中断可恢复。读写线程同时发现断链时只重建一次，保留双向序号。
    private synchronized void reconnect(Socket old) throws IOException {
        if (closed || exiting || !worldSent) throw malformed();
        if (old != socket) return;
        if (++reconnects > 2) throw malformed();
        old.close();
        pending.set(new long[]{0, 0, 0, 0});
        socket = new Socket();
        connect();
    }

    private synchronized void write(JsonObject obj) throws IOException {
        obj.addProperty("id", ++sent);
        byte[] data = (obj + "\n").getBytes(StandardCharsets.UTF_8);
        if (data.length > 4096) throw malformed();
        socket.getOutputStream().write(data);
    }

    private void transmit() {
        try {
            while (!closed) {
                JsonObject obj = events.poll(2, TimeUnit.SECONDS);
                if (obj == null) obj = event("heartbeat");
                String type = obj.get("type").getAsString();
                synchronized (this) {
                    try { write(obj); }
                    catch (SocketException broken) {
                        if (!type.equals("heartbeat") && !type.equals("viewport_applied")) throw broken;
                        reconnect(socket);
                    }
                    if (type.equals("world_ready")) worldSent = true;
                }
                if (type.equals("save_complete") || type.equals("error")) break;
            }
        } catch (IOException | InterruptedException ignored) {
            // 宿主丢失也应让客户端按正常路径退出。
        } finally { close(); }
    }

    private void receive() {
        try {
            while (!exiting) {
                Socket current = socket;
                try {
                    var in = new BufferedInputStream(current.getInputStream());
                    while (!exiting && current == socket) accept(line(in, 4096));
                } catch (EOFException | SocketException broken) {
                    reconnect(current);
                }
            }
        } catch (IOException | RuntimeException e) { close(); }
    }

    private void accept(JsonObject o) throws IOException {
        number(o, "v", 1, 1);
        if (!session.equals(text(o, "session", 256))) throw malformed();
        long id = number(o, "id", 1, Long.MAX_VALUE);
        if (id <= received) throw malformed();
        received = id;
        switch (text(o, "type", 32)) {
            case "save_exit" -> exiting = true;
            case "viewport" -> {
                if (!(o.get("visible") instanceof JsonPrimitive p) || !p.isBoolean()) throw malformed();
                boolean show = p.getAsBoolean();
                long w = number(o, "width", show ? 1 : 0, 16384);
                long h = number(o, "height", show ? 1 : 0, 16384);
                pending.set(new long[]{id, show ? 1 : 0, w, h});
            }
            default -> throw malformed();
        }
    }

    // 空表示无更新；零长度表示退出；非空为最近一次视口（旧尺寸允许被覆盖）。
    long[] poll() { return exiting ? new long[0] : pending.getAndSet(null); }

    void post(String type, long value) {
        var obj = event(type);
        switch (type) {
            case "window_ready" -> obj.addProperty("hwnd", value);
            case "viewport_applied" -> obj.addProperty("request_id", value);
            case "world_ready", "save_complete" -> { }
            case "error" -> obj.addProperty("message", "受管游戏启动或保存未完成");
            default -> throw new IllegalArgumentException();
        }
        if (!events.offer(obj)) close();
        if (type.equals("save_complete") || type.equals("error")) {
            try { finished.await(2, TimeUnit.SECONDS); }
            catch (InterruptedException e) { Thread.currentThread().interrupt(); }
        }
    }

    @Override public void close() {
        closed = exiting = true;
        try { socket.close(); } catch (IOException ignored) { }
        finished.countDown();
    }
}
