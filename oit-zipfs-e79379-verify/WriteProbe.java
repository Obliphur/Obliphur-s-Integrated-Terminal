import java.nio.file.*;
import java.util.Map;
import java.util.zip.ZipOutputStream;
class WriteProbe {
    public static void main(String[] args) throws Exception {
        System.out.println("JDK="+Runtime.version()+" cwd="+Path.of("").toAbsolutePath());
        Path jar = Path.of("new-probe.jar");
        try (var zip = new ZipOutputStream(Files.newOutputStream(jar,StandardOpenOption.CREATE_NEW))) {zip.finish();}
        System.out.println("create=true writable="+Files.isWritable(jar));
        try (var fs=FileSystems.newFileSystem(jar,Map.of())) {
            System.out.println("readOnly="+fs.isReadOnly());
            Files.writeString(fs.getPath("/check"),"ok",StandardOpenOption.CREATE_NEW);
        }
        try (var fs=FileSystems.newFileSystem(jar,Map.of())) {
            if (!Files.readString(fs.getPath("/check")).equals("ok")) throw new java.io.IOException("readback");
        }
        System.out.println("ZipFS write and readback OK");
    }
}
