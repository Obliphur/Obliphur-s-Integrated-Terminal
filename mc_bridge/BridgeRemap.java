// Development-only Fabric Tiny Remapper build. Never places game classes in the bridge.
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import net.fabricmc.tinyremapper.*;
import net.fabricmc.tinyremapper.extension.mixin.MixinExtension;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class BridgeRemap {
    private static void require(boolean ok, String message) throws IOException {
        if (!ok) throw new IOException(message);
    }
    private static ClassNode read(byte[] data) {
        var node = new ClassNode();
        new ClassReader(data).accept(node, ClassReader.SKIP_DEBUG | ClassReader.SKIP_FRAMES);
        return node;
    }
    private static Object value(AnnotationNode annotation, String key) {
        if (annotation.values != null) for (int i=0; i<annotation.values.size(); i+=2)
            if (key.equals(annotation.values.get(i))) return annotation.values.get(i+1);
        return null;
    }
    private static List<AnnotationNode> annotations(List<AnnotationNode> visible, List<AnnotationNode> invisible) {
        var all = new ArrayList<AnnotationNode>();
        if (visible != null) all.addAll(visible);
        if (invisible != null) all.addAll(invisible);
        return all;
    }
    private static int verify(ClassNode node, Path client) throws IOException {
        var mixin = annotations(node.visibleAnnotations,node.invisibleAnnotations).stream()
            .filter(a -> a.desc.equals("Lorg/spongepowered/asm/mixin/Mixin;")).findFirst().orElseThrow();
        String owner = ((Type)((List<?>)value(mixin,"value")).getFirst()).getInternalName();
        // MinecraftServer keeps its binary name in both namespaces in 1.21.1.
        String expected = switch (node.name) {
            case "oit/bridge/mixin/ServerMixin" -> "net/minecraft/server/MinecraftServer";
            case "oit/bridge/mixin/ClientMixin" -> "net/minecraft/class_310";
            case "oit/bridge/mixin/KeyboardMixin" -> "net/minecraft/class_309";
            case "oit/bridge/mixin/MouseMixin" -> "net/minecraft/class_312";
            case "oit/bridge/mixin/WindowMixin" -> "net/minecraft/class_1041";
            default -> throw new IOException("unknown mixin: " + node.name);
        };
        require(owner.equals(expected), "wrong owner: " + owner + ", expected " + expected);
        var target = read(Files.readAllBytes(client.resolve(owner + ".class")));
        for (var field : node.fields) for (var a : annotations(field.visibleAnnotations,field.invisibleAnnotations))
            if (a.desc.endsWith("/Shadow;")) require(target.fields.stream().anyMatch(f -> f.name.equals(field.name) && f.desc.equals(field.desc)), "missing shadow " + field.name);
        int count = 0;
        for (var method : node.methods) for (var a : annotations(method.visibleAnnotations,method.invisibleAnnotations)) {
            if (a.desc.endsWith("/Shadow;")) require(target.methods.stream().anyMatch(m -> m.name.equals(method.name) && m.desc.equals(method.desc)), "missing shadow " + method.name);
            if (!a.desc.endsWith("/Inject;") && !a.desc.endsWith("/Redirect;")) continue;
            for (Object item : (List<?>)value(a,"method")) {
                String selector = (String)item;
                var matches = target.methods.stream().filter(m -> selector.equals(m.name) || selector.equals(m.name + m.desc)).toList();
                require(matches.size()==1, "missing or ambiguous " + owner + "." + selector);
                if (a.desc.endsWith("/Redirect;")) {
                    String call = (String)value((AnnotationNode)value(a,"at"),"target");
                    int hits=0;
                    for (var insn : matches.getFirst().instructions) if (insn instanceof MethodInsnNode m && call.equals("L"+m.owner+";"+m.name+m.desc)) hits++;
                    System.out.println(call + " hits=" + hits);
                    require(hits==1 || (hits==0 && Integer.valueOf(0).equals(value(a,"require"))), "redirect target " + call);
                }
                count++;
            }
        }
        System.out.println(node.name + " -> " + owner + " selectors=" + count);
        return count;
    }
    public static void main(String[] args) throws Exception {
        if (args.length!=5) throw new IllegalArgumentException("compiled classes, named client directory, intermediary client directory, Yarn tiny, new output jar");
        Path input=Path.of(args[0]), named=Path.of(args[1]), intermediary=Path.of(args[2]), mappings=Path.of(args[3]), output=Path.of(args[4]);
        require(!Files.exists(output), "output already exists");
        var files = new TreeMap<String,byte[]>();
        var remapper=TinyRemapper.newRemapper().withMappings(TinyUtils.createTinyMappingProvider(mappings,"named","intermediary"))
            .extension(new MixinExtension()).build();
        try {
            remapper.readClassPath(named);
            remapper.readInputs(input);
            remapper.apply((name,data) -> {
                if (!name.startsWith("oit/bridge/")) throw new IllegalArgumentException(name);
                if (!name.matches("oit/bridge/ProtocolCheck(\\$.*)?")) synchronized (files) { files.put(name+".class",data); }
            });
        } finally { remapper.finish(); }
        int mixins=0, selectors=0;
        for (var entry : files.entrySet()) if (entry.getKey().endsWith("Mixin.class")) {
            selectors+=verify(read(entry.getValue()),intermediary); mixins++;
        }
        require(mixins==5 && selectors==14, "unexpected hooks: " + mixins + "/" + selectors);
        for (String name : List.of("Bootstrap","Managed","VoidSave","Protocol")) require(files.containsKey("oit/bridge/"+name+".class"),name);
        Path resources=Path.of("src/main/resources");
        files.put("fabric.mod.json",Files.readAllBytes(resources.resolve("fabric.mod.json")));
        String config=Files.readString(resources.resolve("oit-bridge.mixins.json"));
        // MixinExtension maps annotation selectors in-place, so this build needs no AP refmap.
        config=config.replace("  \"refmap\": \"oit-bridge-refmap.json\",", "");
        require(!config.contains("refmap"),"unexpected mixin config");
        files.put("oit-bridge.mixins.json",config.getBytes(java.nio.charset.StandardCharsets.UTF_8));
        try (var zip = new ZipOutputStream(Files.newOutputStream(output,StandardOpenOption.CREATE_NEW))) {
            for (var entry : files.entrySet()) {
                var item=new ZipEntry(entry.getKey()); item.setTimeLocal(java.time.LocalDateTime.of(2000,1,1,0,0));
                zip.putNextEntry(item); zip.write(entry.getValue()); zip.closeEntry();
            }
        }
        System.out.println("intermediary bridge candidate: " + output + " entries=" + files.size());
    }
}
