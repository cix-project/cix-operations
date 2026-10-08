using Cix.Native;
using System.Security.Cryptography;

if (args.Length != 2) throw new ArgumentException("usage: Consumer ABSOLUTE_NATIVE_LIBRARY OUTPUT_DIRECTORY");
string library = Path.GetFullPath(args[0]);
string output = Path.GetFullPath(args[1]);
Directory.CreateDirectory(output);
CixNative.ConfigureLibrary(library);
byte[] binary = new byte[16384];
uint state = 0x12345678;
for (int i = 0; i < binary.Length; i++) {
    state ^= state << 13; state ^= state >> 17; state ^= state << 5;
    binary[i] = (byte)state;
}
const int capacity = 1 << 20;
var options = CixOptionsV1.Create(CixProfile.Fast, 1, capacity, 64UL << 20);
CixContext context;
using (context = CixNative.Create(options)) {
    foreach (var fixture in new[] { (Name: "binary", Data: binary), (Name: "empty", Data: Array.Empty<byte>()) }) {
        File.WriteAllBytes(Path.Combine(output, fixture.Name + ".input"), fixture.Data);
        byte[]? previous = null;
        for (int repeat = 0; repeat < 2; repeat++) {
            byte[] archive = context.Encode(fixture.Data, capacity);
            if (archive.Length == 0) throw new InvalidOperationException("Empty archive");
            if (previous is not null && !archive.AsSpan().SequenceEqual(previous))
                throw new InvalidOperationException("Repeated Encode changed archive");
            File.WriteAllBytes(Path.Combine(output, $"{fixture.Name}-{repeat}.cix"), archive);
            Console.WriteLine($"PASS Encode {fixture.Name}-{repeat} input={fixture.Data.Length} archive={archive.Length} sha256={Convert.ToHexString(SHA256.HashData(archive))}");
            previous = archive;
        }
    }
    // Record the actual resolved native and managed runtime loader mappings.
    File.WriteAllText(Path.Combine(output, "producer-maps.txt"), File.ReadAllText("/proc/self/maps"));
}
context.Dispose();
if (!context.IsClosed) throw new InvalidOperationException("SafeHandle remains open");
try {
    context.Encode(binary, capacity); // Valid limits reach DangerousAddRef.
    throw new InvalidOperationException("Encode accepted disposed handle");
} catch (ObjectDisposedException) {
    Console.WriteLine("PASS using/Dispose twice and ObjectDisposedException with valid arguments");
}
