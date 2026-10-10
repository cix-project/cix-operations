using Cix.Native;

Console.WriteLine("PACKAGE_ASSEMBLY " + typeof(CixNative).Assembly.Location);

static void Require(bool condition, string message) {
    if (!condition) throw new Exception(message);
}
static void Refuses<T>(Action operation, string name) where T : Exception {
    try { operation(); } catch (T) { Console.WriteLine($"PASS {name}"); return; }
    throw new Exception($"Expected {typeof(T).Name}: {name}");
}
static void CodecRefuses(Action operation, string name) {
    try { operation(); }
    catch (InvalidDataException) { Console.WriteLine($"PASS {name}"); return; }
    catch (InvalidOperationException) { Console.WriteLine($"PASS {name}"); return; }
    throw new Exception($"Expected codec refusal: {name}");
}
static byte[] Encode(byte[] bytes, CixOptionsV1 options, int bufferSize = 257, int fragment = 7) {
    using var source = new FragmentedSource(bytes, fragment);
    using var destination = new ObservedSink();
    CixStreams.Encode(source, destination, options, (ulong)bytes.Length, bufferSize);
    Require(!source.WasDisposed && !destination.WasDisposed, "adapter closed caller streams");
    Require(destination.LargestWrite <= bufferSize, "output exceeded scratch");
    return destination.ToArray();
}
static byte[] Decode(byte[] bytes, CixOptionsV1 options, int bufferSize = 113, int fragment = 13) {
    using var source = new FragmentedSource(bytes, fragment);
    using var destination = new ObservedSink();
    CixStreams.Decode(source, destination, options, (ulong)bytes.Length, bufferSize);
    Require(!source.WasDisposed && !destination.WasDisposed, "adapter closed caller streams");
    Require(destination.LargestWrite <= bufferSize, "decode output exceeded scratch");
    return destination.ToArray();
}

if (args.Length != 2) throw new ArgumentException("usage: PackageConsumer ABSOLUTE_LIBRARY OUTPUT_DIRECTORY");
CixNative.ConfigureLibrary(args[0]);
Directory.CreateDirectory(args[1]);
var restorationPairs = new List<string>();
void SaveArchive(string name, byte[] input, byte[] archive) {
    File.WriteAllBytes(Path.Combine(args[1], name + ".input"), input);
    File.WriteAllBytes(Path.Combine(args[1], name + ".cix"), archive);
    restorationPairs.Add(name);
}
var options = CixOptionsV1.Create(CixProfile.Fast, outputLimit: 1UL << 20, memoryLimit: 32UL << 20);
var fixtures = new[] {
    Array.Empty<byte>(),
    Enumerable.Range(0, 4097).Select(i => (byte)(i * 31 + (i >> 4))).ToArray(),
    Enumerable.Range(0, 196613).Select(i => (byte)(i * 17 + (i >> 10))).ToArray()
};
byte[] binaryArchive = Array.Empty<byte>();
for (int i = 0; i < fixtures.Length; i++) {
    var input = fixtures[i];
    var archive = Encode(input, options);
    Require(input.AsSpan().SequenceEqual(Decode(archive, options)), "stream restoration mismatch");
    var repeated = Encode(input, options);
    Require(archive.AsSpan().SequenceEqual(repeated), "repeated archive mismatch");
    SaveArchive($"fixture-{i}", input, archive);
    SaveArchive($"fixture-{i}-repeat", input, repeated);
    if (i == 1) binaryArchive = archive;
    Console.WriteLine($"PASS fixture-{i} input={input.Length} archive={archive.Length}");
}
var oneByteArchive = Encode(fixtures[1], options, 1, 1);
Require(fixtures[1].AsSpan().SequenceEqual(Decode(oneByteArchive, options, 1, 1)), "single-byte progress failed");
SaveArchive("one-byte", fixtures[1], oneByteArchive);
Console.WriteLine("PASS one-byte backpressure");
CodecRefuses(() => Decode(Array.Empty<byte>(), options), "missing archive");
CodecRefuses(() => Decode(binaryArchive[..^1], options), "truncated footer");
var malformed = (byte[])binaryArchive.Clone(); malformed[0] ^= 0x80;
CodecRefuses(() => Decode(malformed, options), "malformed header");
var corrupt = (byte[])binaryArchive.Clone(); corrupt[^1] ^= 1;
CodecRefuses(() => Decode(corrupt, options), "whole checksum");
var trailing = binaryArchive.Concat(new byte[] { 99 }).ToArray();
CodecRefuses(() => Decode(trailing, options, 113, trailing.Length), "buffered trailing bytes");
CodecRefuses(() => Decode(trailing, options, 113, 1), "later-read trailing byte");
using (var input = new FragmentedSource(fixtures[1], 7))
using (var output = new ObservedSink()) {
    Refuses<InvalidDataException>(() => CixStreams.Encode(input, output, options, 3), "encode input cap");
    Require(!input.WasDisposed && !output.WasDisposed, "cap failure closed callers");
}
using (var input = new FragmentedSource(binaryArchive, 7))
using (var output = new ObservedSink())
    Refuses<InvalidDataException>(() => CixStreams.Decode(input, output, options, 3), "decode input cap");
var limited = options; limited.OutputLimit = 1;
CodecRefuses(() => Encode(fixtures[1], limited), "encode output cap");
CodecRefuses(() => Decode(binaryArchive, limited), "decode output cap");
using (var input = new FragmentedSource(fixtures[1], 7))
using (var output = new ObservedSink()) {
    Refuses<ArgumentOutOfRangeException>(() => CixStreams.Encode(input, output, options, bufferSize: 0), "zero scratch");
    Refuses<ArgumentOutOfRangeException>(() => CixStreams.Encode(input, output, options, bufferSize: (1 << 20) + 1), "oversized scratch");
    var tiny = options; tiny.MemoryLimit = 2;
    Refuses<ArgumentOutOfRangeException>(() => CixStreams.Encode(input, output, tiny, bufferSize: 1), "scratch memory reservation");
    Refuses<OperationCanceledException>(() => CixStreams.Encode(input, output, options, cancellationToken: new CancellationToken(true)), "cancel before encode");
    Refuses<OperationCanceledException>(() => CixStreams.Decode(input, output, options, cancellationToken: new CancellationToken(true)), "cancel before decode");
    Require(input.ReadCalls == 0 && output.Length == 0, "pre-cancel performed IO");
}
foreach (bool encode in new[] { true, false }) {
    using var cancellation = new CancellationTokenSource();
    using var source = new FragmentedSource(encode ? fixtures[1] : binaryArchive, 7, cancellation);
    using var sink = new ObservedSink();
    Refuses<OperationCanceledException>(() => {
        if (encode) CixStreams.Encode(source, sink, options, cancellationToken: cancellation.Token);
        else CixStreams.Decode(source, sink, options, cancellationToken: cancellation.Token);
    }, encode ? "cancel after encode read" : "cancel after decode read");
    Require(source.ReadCalls == 1 && sink.Length == 0 && !source.WasDisposed && !sink.WasDisposed, "cancel read boundary/lifetime");
}
foreach (bool encode in new[] { true, false }) {
    using var cancellation = new CancellationTokenSource();
    using var source = new FragmentedSource(encode ? fixtures[1] : binaryArchive, 7);
    using var sink = new ObservedSink(cancel: cancellation);
    Refuses<OperationCanceledException>(() => {
        if (encode) CixStreams.Encode(source, sink, options, cancellationToken: cancellation.Token);
        else CixStreams.Decode(source, sink, options, cancellationToken: cancellation.Token);
    }, encode ? "cancel after encode write" : "cancel after decode write");
    Require(sink.WriteCalls == 1 && !source.WasDisposed && !sink.WasDisposed, "cancel write boundary/lifetime");
}
using (var source = new FragmentedSource(fixtures[1], 7))
using (var sink = new ObservedSink(fail: true)) {
    Refuses<IOException>(() => CixStreams.Encode(source, sink, options), "destination IO failure");
    Require(!source.WasDisposed && !sink.WasDisposed, "IO error closed caller streams");
}
using (var same = new MemoryStream())
    Refuses<ArgumentException>(() => CixStreams.Encode(same, same, options), "same stream refusal");
var disposedEncoder = CixStreamEncoder.Create(options); disposedEncoder.Dispose(); disposedEncoder.Dispose();
Refuses<ObjectDisposedException>(() => disposedEncoder.Process(ReadOnlySpan<byte>.Empty, new byte[1]), "encoder disposed");
var disposedDecoder = CixStreamDecoder.Create(options); disposedDecoder.Dispose(); disposedDecoder.Dispose();
Refuses<ObjectDisposedException>(() => disposedDecoder.Finish(new byte[1]), "decoder disposed");
// An unrelated successful call after all refused/cancelled operations proves no shared pump state.
var isolationArchive = Encode(fixtures[1], options);
Require(fixtures[1].AsSpan().SequenceEqual(Decode(isolationArchive, options)), "post-failure isolation");
SaveArchive("post-failure", fixtures[1], isolationArchive);
File.WriteAllText(Path.Combine(args[1], "restoration-pairs.json"), System.Text.Json.JsonSerializer.Serialize(restorationPairs));
Console.WriteLine("PASS post-failure isolation");
foreach (var line in File.ReadLines("/proc/self/maps")) Console.WriteLine(line);
Console.WriteLine("PASS installed .NET package Stream consumer");

sealed class FragmentedSource : Stream {
    private readonly byte[] data;
    private readonly int fragment;
    private readonly CancellationTokenSource? cancellation;
    private int offset;
    public int ReadCalls { get; private set; }
    public bool WasDisposed { get; private set; }
    public FragmentedSource(byte[] data, int fragment, CancellationTokenSource? cancellation = null) {
        this.data = data; this.fragment = fragment; this.cancellation = cancellation;
    }
    public override int Read(byte[] buffer, int at, int count) {
        ObjectDisposedException.ThrowIf(WasDisposed, this);
        ReadCalls++;
        int length = Math.Min(Math.Min(count, fragment), data.Length - offset);
        Array.Copy(data, offset, buffer, at, length); offset += length;
        if (length > 0) cancellation?.Cancel();
        return length;
    }
    protected override void Dispose(bool disposing) { WasDisposed = true; base.Dispose(disposing); }
    public override bool CanRead => !WasDisposed;
    public override bool CanSeek => false;
    public override bool CanWrite => false;
    public override long Length => throw new NotSupportedException();
    public override long Position { get => throw new NotSupportedException(); set => throw new NotSupportedException(); }
    public override void Flush() => throw new NotSupportedException();
    public override long Seek(long offset, SeekOrigin origin) => throw new NotSupportedException();
    public override void SetLength(long value) => throw new NotSupportedException();
    public override void Write(byte[] buffer, int offset, int count) => throw new NotSupportedException();
}
sealed class ObservedSink : MemoryStream {
    private readonly CancellationTokenSource? cancel;
    private readonly bool fail;
    public bool WasDisposed { get; private set; }
    public int WriteCalls { get; private set; }
    public int LargestWrite { get; private set; }
    public ObservedSink(CancellationTokenSource? cancel = null, bool fail = false) { this.cancel = cancel; this.fail = fail; }
    public override void Write(byte[] buffer, int offset, int count) {
        WriteCalls++; LargestWrite = Math.Max(LargestWrite, count);
        if (fail) throw new IOException("deliberate destination failure");
        base.Write(buffer, offset, count); cancel?.Cancel();
    }
    protected override void Dispose(bool disposing) { WasDisposed = true; base.Dispose(disposing); }
}
