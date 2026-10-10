import dev.cix.binding.NativeCix;
import java.io.ByteArrayOutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.concurrent.TimeUnit;

/** Independent installed-JAR consumer of the public CIX Java API. */
public final class Main {
    static final int CAP = 7, LIMIT = 1 << 20, MAX_CALLS = 200000;
    static final NativeCix.Options OPTIONS = new NativeCix.Options(NativeCix.DEFAULT, 1, LIMIT, 64L << 20);
    static Path output, decoder;
    static int restoredCases;
    static void check(boolean value, String message) {
        if (!value) throw new AssertionError(message);
    }
    static byte[] binary(int size, int seed) {
        byte[] bytes = new byte[size];
        int value = seed;
        for (int i = 0; i < size; i++) {
            value ^= value << 13; value ^= value >>> 17; value ^= value << 5;
            bytes[i] = (byte) value;
        }
        return bytes;
    }
    static final class Capture {
        final ByteArrayOutputStream archive = new ByteArrayOutputStream();
        final StringBuilder progress = new StringBuilder();
        int calls, consumed, backpressure, flushCalls, finishCalls;
        NativeCix.State record(String operation, int offered, NativeCix.ProgressAndBytes result) {
            var p = result.progress();
            check(++calls <= MAX_CALLS, "call bound");
            check(p.consumed() >= 0 && p.consumed() <= offered, "consumed bound");
            check(p.produced() >= 0 && p.produced() <= CAP && p.produced() == result.bytes().length, "produced bound");
            check(archive.size() + p.produced() <= LIMIT, "archive bound");
            check(p.state() != null, "missing state");
            if (p.state() == NativeCix.State.NEEDS_OUTPUT) {
                backpressure++;
                check(p.consumed() != 0 || p.produced() != 0, "stalled backpressure");
            }
            if (!operation.equals("Process")) check(p.consumed() == 0, "flush/finish consumed input");
            if (operation.equals("Flush")) flushCalls++;
            if (operation.equals("Finish")) finishCalls++;
            consumed += p.consumed(); archive.writeBytes(result.bytes());
            progress.append(operation).append(" offered=").append(offered)
                .append(" consumed=").append(p.consumed()).append(" produced=").append(p.produced())
                .append(" state=").append(p.state()).append('\n');
            return p.state();
        }
    }
    static void encode(NativeCix.Encoder encoder, String name, byte[] input) throws Exception {
        Capture capture = new Capture();
        int pos = 0, fragment = 0;
        int[] fragments = {1, 17, 3, 257, 2, 4093, 31};
        if (input.length == 0) {
            NativeCix.State state = capture.record("Process", 0, encoder.process(new byte[0], new byte[CAP]));
            check(state != NativeCix.State.FINISHED, "empty Process prematurely finished");
            while (state == NativeCix.State.NEEDS_OUTPUT)
                state = capture.record("Process", 0, encoder.process(new byte[0], new byte[CAP]));
        }
        while (pos < input.length) {
            int end = Math.min(input.length, pos + fragments[fragment++ % fragments.length]);
            NativeCix.State state = NativeCix.State.NEEDS_INPUT;
            while (pos < end || state == NativeCix.State.NEEDS_OUTPUT) {
                byte[] offered = Arrays.copyOfRange(input, pos, end);
                var result = encoder.process(offered, new byte[CAP]);
                state = capture.record("Process", offered.length, result);
                check(state != NativeCix.State.FINISHED, "premature Process finish");
                check(offered.length == 0 || result.progress().consumed() != 0 || result.progress().produced() != 0,
                      "stalled offered input");
                pos += result.progress().consumed();
            }
            do {
                state = capture.record("Flush", 0, encoder.flush(new byte[CAP]));
                check(state != NativeCix.State.FINISHED, "Flush finished archive");
            } while (state == NativeCix.State.NEEDS_OUTPUT);
        }
        if (input.length == 0) {
            NativeCix.State state;
            do { state = capture.record("Flush", 0, encoder.flush(new byte[CAP]));
                 check(state != NativeCix.State.FINISHED, "empty Flush finished archive");
            } while (state == NativeCix.State.NEEDS_OUTPUT);
        }
        NativeCix.State state;
        do {
            var result = encoder.finish(new byte[CAP]);
            state = capture.record("Finish", 0, result);
            check(state == NativeCix.State.FINISHED ||
                  (state == NativeCix.State.NEEDS_OUTPUT && result.progress().produced() > 0), "Finish stalled");
        } while (state != NativeCix.State.FINISHED);
        check(pos == input.length && capture.consumed == input.length, "actual consumed total");
        check(capture.flushCalls > 0 && capture.finishCalls > 0 && capture.backpressure > 0, "missing bounded stream operations");
        byte[] archive = capture.archive.toByteArray();
        check(archive.length >= 5 && Arrays.equals(Arrays.copyOf(archive, 5), new byte[]{'C','I','X','G','1'}), "stream magic");
        Path archivePath = output.resolve(name + ".cix"), expected = output.resolve(name + ".expected");
        Path restored = output.resolve(name + ".restored");
        Files.write(archivePath, archive); Files.write(expected, input);
        Files.writeString(output.resolve(name + ".java-progress.log"), capture.progress.toString());
        Process process = new ProcessBuilder(decoder.toString(), archivePath.toString(), expected.toString(), restored.toString())
            .redirectErrorStream(true).redirectOutput(output.resolve(name + ".c-decoder.log").toFile()).start();
        if (!process.waitFor(20, TimeUnit.SECONDS)) {
            process.destroyForcibly();
            check(process.waitFor(5, TimeUnit.SECONDS), "decoder not reaped after timeout");
            throw new AssertionError("decoder timeout");
        }
        check(process.exitValue() == 0, "public C stream decoder failed");
        check(Arrays.equals(input, Files.readAllBytes(restored)), "exact public C restoration");
        restoredCases++;
    }
    static void cancelled(Runnable operation) {
        try { operation.run(); }
        catch (NativeCix.CancelledException expected) { return; }
        throw new AssertionError("expected NativeCix.CancelledException");
    }
    public static void main(String[] args) throws Exception {
        check(args.length == 5, "usage: installed-jar absolute-native absolute-jni absolute-public-C-decoder absolute-output");
        Path installedJar = Path.of(args[0]).toRealPath();
        Path loadedJar = Path.of(NativeCix.class.getProtectionDomain().getCodeSource().getLocation().toURI()).toRealPath();
        check(Files.isRegularFile(installedJar) && loadedJar.equals(installedJar), "wrapper must load from installed JAR");
        Path nativeLibrary = Path.of(args[1]).toRealPath(), jniLibrary = Path.of(args[2]).toRealPath();
        decoder = Path.of(args[3]).toRealPath(); output = Path.of(args[4]);
        check(Arrays.stream(args).allMatch(arg -> Path.of(arg).isAbsolute()), "absolute paths required");
        check(Files.isExecutable(decoder), "accepted public C decoder executable required");
        Files.createDirectory(output);
        check(nativeLibrary.getParent().equals(jniLibrary.getParent()), "installed libraries must be adjacent");
        NativeCix.load(nativeLibrary, jniLibrary);
        byte[] bufferInput = binary(1031, 23);
        try (var context = NativeCix.context(OPTIONS)) {
            byte[] archive = context.encode(bufferInput);
            check(Arrays.equals(bufferInput, context.decode(archive)), "complete-buffer roundtrip");
            context.close(); context.close();
        }
        try (var encoder = NativeCix.encoder(OPTIONS)) { encode(encoder, "fragmented-binary", binary(65539, 7)); }
        try (var encoder = NativeCix.encoder(OPTIONS)) { encode(encoder, "empty", new byte[0]); }
        try (var encoder = NativeCix.encoder(OPTIONS); var unrelated = NativeCix.encoder(OPTIONS)) {
            encoder.cancel();
            cancelled(() -> encoder.process(new byte[]{1}, new byte[CAP]));
            cancelled(() -> encoder.flush(new byte[CAP]));
            cancelled(() -> encoder.finish(new byte[CAP]));
            encode(unrelated, "unrelated-after-cancel", binary(8184, 17));
            encoder.reset(); encode(encoder, "reset-after-cancel", binary(4111, 19));
            encoder.close(); encoder.close(); unrelated.close(); unrelated.close();
        }
        var cancelledForClose = NativeCix.encoder(OPTIONS);
        cancelledForClose.cancel(); cancelledForClose.close(); cancelledForClose.close();
        String maps = Files.readString(Path.of("/proc/self/maps"));
        check(maps.contains(nativeLibrary.toString()) && maps.contains(jniLibrary.toString()), "actual JNI/native mapping absent");
        Files.writeString(output.resolve("loaded-maps.txt"), maps);
        Files.writeString(output.resolve("result.txt"), "Installed JAR Java public API PASS cases=" + restoredCases +
            " local CancelledException Process/Flush/Finish; Reset and unrelated handle; idempotent close\n" +
            "jar=" + loadedJar + "\nnative=" + nativeLibrary + "\njni=" + jniLibrary + "\ndecoder=" + decoder + "\n");
        check(restoredCases == 4, "missing restoration case");
    }
}
