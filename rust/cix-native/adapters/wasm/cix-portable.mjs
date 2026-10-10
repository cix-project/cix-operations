const U32_MAX = 0xffffffff;
function u32(value, name, minimum = 0) {
  if (!Number.isSafeInteger(value) || value < minimum || value > U32_MAX) {
    throw new RangeError(`${name} must be an integer from ${minimum} through ${U32_MAX}`);
  }
  return value;
}
function byteInput(input) {
  if (!(input instanceof Uint8Array)) throw new TypeError('portable input must be Uint8Array');
  u32(input.length, 'input length');
}
// Browser/Node wrapper for the allocation-explicit cix-portable ABI.
export class PortableCix {
  constructor(instance) { this.instance = instance; this.e = instance.exports; }
  static async instantiate(bytes, imports = {}) {
    const { instance } = await WebAssembly.instantiate(bytes, imports);
    return new PortableCix(instance);
  }
  static async fromFetch(url, imports = {}) {
    const response = await fetch(url);
    if (!response.ok) throw new Error(`WASM fetch failed (${response.status})`);
    try {
      const { instance } = await WebAssembly.instantiateStreaming(response, imports);
      return new PortableCix(instance);
    } catch (first) {
      const retry = await fetch(url);
      if (!retry.ok) throw new Error(`WASM fetch retry failed (${retry.status})`);
      try { return await PortableCix.instantiate(await retry.arrayBuffer(), imports); }
      catch { throw first; }
    }
  }
  bytes(ptr, length) { return new Uint8Array(this.e.memory.buffer, ptr, length); }
  alloc(length) {
    u32(length, 'allocation length');
    const ptr = this.e.cix_portable_alloc(length);
    if (!ptr && length) throw new Error('WASM allocation failed');
    return ptr;
  }
  free(ptr, length) { this.e.cix_portable_free(ptr, length); }
  oneShot(name, input, outputCap) {
    byteInput(input); u32(outputCap, 'output capacity');
    let source = 0, target = 0, sourceOwned = false, targetOwned = false;
    try {
      source = this.alloc(input.length); sourceOwned = true;
      target = this.alloc(outputCap); targetOwned = true;
      this.bytes(source, input.length).set(input);
      const used = this.e[name](source, input.length, target, outputCap);
      if (used < 0) throw new Error(`${name} failed (${used})`);
      if (used > outputCap) throw new Error(`${name} returned invalid output length`);
      return this.bytes(target, used).slice();
    } finally {
      try { if (targetOwned) this.free(target, outputCap); }
      finally { if (sourceOwned) this.free(source, input.length); }
    }
  }
  encode(input, outputCap) { return this.oneShot('cix_portable_encode', input, outputCap); }
  decode(input, outputCap) { return this.oneShot('cix_portable_decode', input, outputCap); }
  encodeStream(source, { outputLimit, outputChunkSize = 16384 } = {}) {
    u32(outputLimit, 'encode output limit', 54);
    return this.#stream('encode', source, outputLimit, outputChunkSize);
  }
  decodeStream(source, { outputLimit, archiveLimit, outputChunkSize = 16384 } = {}) {
    u32(outputLimit, 'decode output limit'); u32(archiveLimit, 'archive limit', 54);
    return this.#stream('decode', source, outputLimit, outputChunkSize, archiveLimit);
  }
  #stream(kind, source, outputLimit, outputChunkSize, archiveLimit = 0) {
    if (!(source instanceof ReadableStream)) throw new TypeError('portable stream source must be a ReadableStream');
    u32(outputChunkSize, 'output chunk size', 1);
    const e = this.e;
    let reader = null, scratch = 0, counts = 0, handle = 0;
    let scratchOwned = false, countsOwned = false;
    let current = null, sourcePtr = 0, sourceOwned = false, sourceAt = 0;
    let done = false, disposed = false, cancelled = false;
    const dispose = () => {
      if (disposed) return;
      disposed = true;
      try {
        if (sourceOwned) { sourceOwned = false; this.free(sourcePtr, current.length); }
      } finally {
        try {
          if (handle) {
            const owned = handle; handle = 0;
            if (kind === 'encode') e.cix_portable_encoder_free(owned);
            else e.cix_portable_decoder_free(owned);
          }
        } finally {
          try { if (scratchOwned) { scratchOwned = false; this.free(scratch, outputChunkSize); } }
          finally {
            try { if (countsOwned) { countsOwned = false; this.free(counts, 8); } }
            finally { if (reader) { const owned = reader; reader = null; owned.releaseLock(); } }
          }
        }
      }
    };
    const next = async () => {
      for (;;) {
        if (cancelled || disposed) return { done: true };
        if (!current && !done) {
          const item = await reader.read();
          // Cancellation may dispose the native handle while read is pending.
          // Never enter WASM or acquire chunk storage after cancellation.
          if (cancelled || disposed) return { done: true };
          if (item.done) done = true;
          else {
            byteInput(item.value);
            current = item.value; sourceAt = 0;
            sourcePtr = this.alloc(current.length); sourceOwned = true;
            this.bytes(sourcePtr, current.length).set(current);
          }
        }
        const remaining = current ? current.length - sourceAt : 0;
        const status = kind === 'encode'
          ? e.cix_portable_encoder_process(handle, sourcePtr + sourceAt, remaining, scratch, outputChunkSize, done && !current ? 1 : 0, counts, counts + 4)
          : e.cix_portable_decoder_process(handle, sourcePtr + sourceAt, remaining, scratch, outputChunkSize, counts, counts + 4);
        if (status < 0) throw new Error(`${kind} stream failed (${status})`);
        const view = new DataView(e.memory.buffer);
        const consumed = view.getUint32(counts, true), produced = view.getUint32(counts + 4, true);
        if (consumed > remaining || produced > outputChunkSize) throw new Error(`${kind} stream returned invalid progress`);
        sourceAt += consumed;
        if (current && sourceAt === current.length) {
          this.free(sourcePtr, current.length); sourceOwned = false;
          current = null; sourcePtr = 0; sourceAt = 0;
        }
        if (produced) return { chunk: this.bytes(scratch, produced).slice(), done: status === 2 };
        if (status === 2) return { done: true };
        if (consumed) continue;
        if (done && kind === 'decode') throw new Error('truncated portable CIXG1 archive');
        if (done && kind === 'encode') continue;
        throw new Error(`${kind} stream made no progress`);
      }
    };
    try {
      reader = source.getReader();
      scratch = this.alloc(outputChunkSize); scratchOwned = true;
      counts = this.alloc(8); countsOwned = true;
      handle = kind === 'encode' ? e.cix_portable_encoder_new(outputLimit) : e.cix_portable_decoder_new(outputLimit, archiveLimit);
      if (!handle) throw new Error(`${kind} stream constructor failed`);
      return new ReadableStream({
        async pull(controller) {
          try {
            const result = await next();
            if (cancelled) return;
            if (result.chunk) controller.enqueue(result.chunk);
            if (result.done) { dispose(); controller.close(); }
          } catch (error) {
            if (cancelled) return;
            // Settle pending source work before releasing its reader lock.
            try { await reader.cancel(error); } catch { /* preserve codec/source error */ }
            finally { dispose(); }
            controller.error(error);
          }
        },
        async cancel(reason) {
          cancelled = true;
          try { await reader.cancel(reason); }
          finally { dispose(); }
        },
      });
    } catch (error) { dispose(); throw error; }
  }
}
