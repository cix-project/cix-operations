namespace Cix.Native;

/// <summary>Bounded synchronous adapters for independent-block CIXG1 streams.</summary>
public static class CixStreams {
    /// <summary>Encodes bytes without seeking or retaining the complete input/output.</summary>
    public static void Encode(Stream source, Stream destination, CixOptionsV1 options,
        ulong inputLimit = 128UL << 20, int bufferSize = 64 << 10,
        CancellationToken cancellationToken = default) =>
        Transfer(source, destination, options, inputLimit, bufferSize, true, cancellationToken);

    /// <summary>Decodes one archive and requires physical EOF after its end frame.</summary>
    public static void Decode(Stream source, Stream destination, CixOptionsV1 options,
        ulong inputLimit = 128UL << 20, int bufferSize = 64 << 10,
        CancellationToken cancellationToken = default) =>
        Transfer(source, destination, options, inputLimit, bufferSize, false, cancellationToken);

    private static void Transfer(Stream source, Stream destination, CixOptionsV1 options,
        ulong inputLimit, int bufferSize, bool encode, CancellationToken token) {
        ArgumentNullException.ThrowIfNull(source);
        ArgumentNullException.ThrowIfNull(destination);
        if (ReferenceEquals(source, destination)) throw new ArgumentException("Source and destination must be distinct streams.");
        if (!source.CanRead || !destination.CanWrite) throw new ArgumentException("Readable source and writable destination required.");
        if (bufferSize < 1 || bufferSize > 1 << 20)
            throw new ArgumentOutOfRangeException(nameof(bufferSize), "Scratch buffer size must be between 1 byte and 1 MiB.");
        ulong scratch = 2UL * (ulong)bufferSize;
        if (scratch >= options.MemoryLimit)
            throw new ArgumentOutOfRangeException(nameof(bufferSize), "Scratch must leave memory for the native codec.");
        // Reserve both managed scratch arrays from the caller's native memory allowance.
        options.MemoryLimit -= scratch;
        token.ThrowIfCancellationRequested();
        using CixStreamHandle handle = encode ? CixStreamEncoder.Create(options) : CixStreamDecoder.Create(options);
        var input = new byte[bufferSize];
        var output = new byte[bufferSize];
        int available = 0, offset = 0;
        ulong read = 0, written = 0;
        bool eof = false;
        CixStreamState state = CixStreamState.NeedsInput;
        while (true) {
            token.ThrowIfCancellationRequested();
            if (!eof && offset == available && state != CixStreamState.NeedsOutput) {
                token.ThrowIfCancellationRequested();
                available = source.Read(input, 0, input.Length);
                token.ThrowIfCancellationRequested();
                if (available < 0 || available > input.Length) throw new IOException("Source returned an invalid read length.");
                offset = 0;
                if ((ulong)available > inputLimit - read) throw new InvalidDataException("Input limit exceeded.");
                read += (ulong)available;
                eof = available == 0;
            }
            token.ThrowIfCancellationRequested();
            var progress = eof && offset == available
                ? handle.Finish(output, token)
                : handle.Process(input.AsSpan(offset, available - offset), output, token);
            token.ThrowIfCancellationRequested();
            offset += progress.Consumed;
            if ((ulong)progress.Produced > options.OutputLimit - written)
                throw new InvalidDataException("Output limit exceeded.");
            if (progress.Produced != 0) {
                // Stream.Write either writes the requested span or throws; it returns no partial count.
                destination.Write(output, 0, progress.Produced);
                token.ThrowIfCancellationRequested();
                written += (ulong)progress.Produced;
            }
            state = progress.State;
            if (state == CixStreamState.Finished) {
                if (offset != available) throw new InvalidDataException("Trailing bytes after CIX archive.");
                if (!eof) {
                    token.ThrowIfCancellationRequested();
                    int trailing = source.Read(input, 0, 1);
                    token.ThrowIfCancellationRequested();
                    if (trailing != 0) throw new InvalidDataException("Trailing bytes after CIX archive.");
                }
                return;
            }
            if (progress.Consumed == 0 && progress.Produced == 0) {
                if (!eof && offset == available && state == CixStreamState.NeedsInput) continue;
                throw new InvalidDataException("CIX stream made no progress.");
            }
        }
    }
}
