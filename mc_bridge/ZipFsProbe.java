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
        Path dir = Path.of("build").toRealPath();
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
