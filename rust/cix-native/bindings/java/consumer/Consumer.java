import dev.cix.binding.NativeCix;
import java.nio.file.Files;
import java.nio.file.Path;

/** CIX-255: complete-buffer Java producer; restoration belongs to a separate C process. */
public final class Consumer {
    private static void closed(NativeCix.Context context) {
        try { context.encode(new byte[0]); throw new AssertionError("encode after close succeeded"); }
        catch (IllegalStateException expected) { }
        try { context.decode(new byte[0]); throw new AssertionError("decode after close succeeded"); }
        catch (IllegalStateException expected) { }
    }
    public static void main(String[] args) throws Exception {
        if (args.length != 3) throw new IllegalArgumentException("NATIVE JNI OUTPUT_DIR");
        Path nativeLibrary = Path.of(args[0]).toRealPath();
        Path shim = Path.of(args[1]).toRealPath();
        NativeCix.load(nativeLibrary, shim);
        NativeCix.load(nativeLibrary, shim); // same-pair idempotence only
        Path out = Path.of(args[2]);
        Files.createDirectories(out);
        String maps = Files.readString(Path.of("/proc/self/maps"));
        if (!maps.contains(" " + nativeLibrary + "\n") || !maps.contains(" " + shim + "\n"))
            throw new AssertionError("explicit native/JNI pair missing from actual process maps");
        Files.writeString(out.resolve("loaded-maps.txt"), maps);
        byte[] binary = new byte[16384];
        int state = 0x25536;
        for (int i = 0; i < binary.length; i++) {
            state = state * 1664525 + 1013904223;
            binary[i] = (byte)(state >>> 24);
        }
        Files.write(out.resolve("binary.input"), binary);
        Files.write(out.resolve("empty.input"), new byte[0]);
        NativeCix.Options options = new NativeCix.Options(NativeCix.FAST, 1, 1L << 20, 64L << 20);
        NativeCix.Context context = NativeCix.context(options);
        try (context) {
            for (int repeat = 0; repeat < 2; repeat++) {
                for (String name : new String[]{"binary", "empty"}) {
                    byte[] input = name.equals("binary") ? binary : new byte[0];
                    byte[] archive = context.encode(input);
                    Files.write(out.resolve(name + "-" + repeat + ".cix"), archive);
                    System.out.println("ENCODE " + name + "-" + repeat + " input=" + input.length + " archive=" + archive.length);
                }
            }
        }
        closed(context); // verifies automatic close
        context.close(); // double close
        closed(context);
        System.out.println("PASS AutoCloseable, double close, encode/decode IllegalStateException after close");
        System.out.println("PAIR native=" + nativeLibrary + " jni=" + shim);
    }
}
