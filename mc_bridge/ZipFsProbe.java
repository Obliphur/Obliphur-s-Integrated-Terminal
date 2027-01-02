import java.nio.file.*;
import java.nio.file.attribute.DosFileAttributes;
import java.util.Map;
import java.util.zip.*;

/** Standalone JDK 21 preflight. Uses only its own unique scratch files. */
class ZipFsProbe {
    interface Step { void run() throws Exception; }
    static int failures;
    static void test(String label, Step step) {
        try { step.run(); System.out.println(label + " OK"); }
        catch (Exception e) { failures++; System.out.println(label + " FAIL " + e); }
    }
    public static void main(String[] args) throws Exception {
        System.out.println(Runtime.version() + " " + System.getProperty("os.name"));
        Path dir = Files.createDirectories(Path.of("build")).toRealPath();
        // 用同一份自制归档区分 Path 与 jar: URI 两个公开入口；只做诊断，不修改访问控制。
        if (args.length == 1 && args[0].equals("--compare-providers")) {
            Path zip = Files.createTempFile(dir, "oit-provider-", ".jar");
            try {
                try (var stream = new ZipOutputStream(Files.newOutputStream(zip))) {
                    stream.putNextEntry(new ZipEntry("seed")); stream.write(1);
                }
                System.out.println("dos.readOnly=" + Files.readAttributes(zip, DosFileAttributes.class).isReadOnly());
                test("open WRITE", () -> {
                    byte[] bytes = Files.readAllBytes(zip);
                    Files.write(zip, bytes, StandardOpenOption.WRITE);
                });
                test("check WRITE", () -> zip.getFileSystem().provider().checkAccess(zip, AccessMode.WRITE));
                for (String mode : new String[]{"Path", "URI"}) test(mode, () -> {
                    try (var fs = mode.equals("Path") ? FileSystems.newFileSystem(zip, Map.of())
                            : FileSystems.newFileSystem(java.net.URI.create("jar:" + zip.toUri()), Map.of())) {
                        System.out.println(mode + " readOnly=" + fs.isReadOnly());
                        Files.createDirectories(fs.getPath("/oit/" + mode));
                        Files.writeString(fs.getPath("/oit/" + mode + "/probe"), "ok");
                    }
                    try (var archive = new ZipFile(zip.toFile())) {
                        if (archive.getEntry("oit/" + mode + "/probe") == null) throw new java.io.IOException("readback");
                    }
                });
            } finally { Files.deleteIfExists(zip); }
            if (failures > 0) System.exit(1);
            return;
        }
        // Loom 的合并器在缺失的目标上创建 ZIP，再建包目录；不同于重开流式归档。
        if (args.length == 1 && args[0].equals("--loom-create")) {
            Path scratch = Files.createTempDirectory(dir, "oit-loom-probe-");
            Path out = scratch.resolve("merged.jar");
            try {
                test("ZipFS create", () -> {
                    try (var fs = FileSystems.newFileSystem(out, Map.of("create", "true"))) {
                        // 同一新建归档、同一进程，区分普通句柄写权限与 ZipFS 初始化时的访问判断。
                        System.out.println("dos.readOnly=" + Files.readAttributes(out, DosFileAttributes.class).isReadOnly()
                                + " isWritable=" + Files.isWritable(out) + " zipfs.readOnly=" + fs.isReadOnly());
                        test("parent WRITE", () -> scratch.getFileSystem().provider().checkAccess(scratch, AccessMode.WRITE));
                        test("archive WRITE", () -> out.getFileSystem().provider().checkAccess(out, AccessMode.WRITE));
                        test("open WRITE", () -> {
                            try (var handle = Files.newByteChannel(out, StandardOpenOption.WRITE)) {
                                if (handle.size() == 0) throw new java.io.IOException("empty archive");
                            }
                        });
                        Files.createDirectories(fs.getPath("/oit/bridge"));
                        Files.writeString(fs.getPath("/oit/bridge/probe"), "ok");
                    }
                    try (var fs = FileSystems.newFileSystem(out, Map.of())) {
                        if (!"ok".equals(Files.readString(fs.getPath("/oit/bridge/probe"))))
                            throw new java.io.IOException("readback");
                    }
                });
            } finally {
                Files.deleteIfExists(out);
                Files.deleteIfExists(scratch);
            }
            if (failures > 0) System.exit(1);
            return;
        }
        if (args.length != 0) throw new IllegalArgumentException("[--loom-create|--compare-providers]");
        Path zip = Files.createTempFile(dir, "oit-zip-", ".jar");
        try {
            try (var stream = new ZipOutputStream(Files.newOutputStream(zip))) {
                stream.putNextEntry(new ZipEntry("seed")); stream.write(1);
            }
            if (Files.getFileAttributeView(zip, java.nio.file.attribute.DosFileAttributeView.class) != null)
                System.out.println("dos.readOnly=" + Files.readAttributes(zip, DosFileAttributes.class).isReadOnly());
            test("checkAccess", () -> zip.getFileSystem().provider().checkAccess(zip, AccessMode.WRITE));
            test("rewrite", () -> { byte[] bytes = Files.readAllBytes(zip); Files.write(zip, bytes, StandardOpenOption.WRITE); });
            test("replace", () -> {
                Path other = Files.createTempFile(dir, "oit-repl-", ".tmp");
                try { Files.write(other, Files.readAllBytes(zip)); Files.move(other, zip, StandardCopyOption.REPLACE_EXISTING); }
                finally { Files.deleteIfExists(other); }
            });
            test("ZipFS", () -> {
                try (var fs = FileSystems.newFileSystem(zip, Map.of())) {
                    System.out.println("zipfs.readOnly=" + fs.isReadOnly());
                    Files.writeString(fs.getPath("/probe"), "ok");
                    System.out.println("entry written; closing");
                }
                try (var fs = FileSystems.newFileSystem(zip, Map.of())) {
                    if (!"ok".equals(Files.readString(fs.getPath("/probe")))) throw new java.io.IOException("readback");
                }
            });
        } finally { Files.deleteIfExists(zip); }
        if (failures > 0) System.exit(1);
    }
}
