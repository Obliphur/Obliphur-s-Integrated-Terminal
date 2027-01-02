import java.nio.file.*;
import java.util.zip.*;
import net.fabricmc.loom.configuration.providers.minecraft.MinecraftJarMerger;

/** 仅用两个自制资源条目测试 Loom 的真实合并器与 ZipFS；不接触游戏文件。 */
class LoomMergeProbe {
    static void seed(Path file, String key, int value) throws Exception {
        try (var zip = new ZipOutputStream(Files.newOutputStream(file, StandardOpenOption.CREATE_NEW))) {
            zip.putNextEntry(new ZipEntry("oit/synthetic/" + key));
            zip.write(value);
        }
    }
    public static void main(String[] args) throws Exception {
        Path dir = Files.createTempDirectory(Path.of("build").toRealPath(), "oit-merge-");
        Path a = dir.resolve("a.jar"), b = dir.resolve("b.jar"), out = dir.resolve("merged.jar");
        try {
            seed(a, "a", 1);
            seed(b, "b", 2);
            try (var merger = new MinecraftJarMerger(a.toFile(), b.toFile(), out.toFile())) {
                merger.merge();
            }
            try (var zip = new ZipFile(out.toFile())) {
                for (int i = 1; i <= 2; i++) {
                    var entry = zip.getEntry("oit/synthetic/" + (i == 1 ? "a" : "b"));
                    if (entry == null || entry.getSize() != 1 || zip.getInputStream(entry).read() != i)
                        throw new AssertionError("合并条目回读失败");
                }
            }
            System.out.println("MinecraftJarMerger synthetic resources 2/2 OK (not remapJar)");
        } finally {
            for (var path : new Path[]{out, b, a, dir}) Files.deleteIfExists(path);
        }
    }
}
