import { PortableCix } from './cix-portable.mjs';
function assert(ok, text) { if (!ok) throw new Error(text); }
function instrument(cix) {
  const real = cix.e, e = { ...real }, allocations = new Map(), handles = new Map();
  const state = { calls: 0, allocCalls: 0, failAllocAt: 0, throwAlloc: false, failConstructor: false, throwConstructor: false, throwBody: false, processAfterFree: 0 };
  e.cix_portable_alloc = length => {
    state.calls++; state.allocCalls++;
    if (state.failAllocAt === state.allocCalls) {
      if (state.throwAlloc) throw new Error('injected allocator exception');
      return 0;
    }
    const ptr = real.cix_portable_alloc(length);
    if (ptr || !length) { const key = `${ptr}:${length}`; allocations.set(key, (allocations.get(key) || 0) + 1); }
    return ptr;
  };
  e.cix_portable_free = (ptr, length) => {
    const key = `${ptr}:${length}`, n = allocations.get(key);
    assert(n > 0, 'free of absent allocation or repeated free');
    if (n === 1) allocations.delete(key); else allocations.set(key, n - 1);
    real.cix_portable_free(ptr, length);
  };
  for (const kind of ['encoder', 'decoder']) {
    const create = `cix_portable_${kind}_new`, release = `cix_portable_${kind}_free`, process = `cix_portable_${kind}_process`;
    e[create] = (...args) => {
      state.calls++;
      if (state.throwConstructor) throw new Error('injected constructor exception');
      if (state.failConstructor) return 0;
      const ptr = real[create](...args); if (ptr) handles.set(`${kind}:${ptr}`, true); return ptr;
    };
    e[release] = ptr => { assert(handles.delete(`${kind}:${ptr}`), 'repeated or absent handle release'); real[release](ptr); };
    e[process] = (ptr, ...args) => {
      state.calls++;
      if (!handles.has(`${kind}:${ptr}`)) { state.processAfterFree++; throw new Error('process after handle release'); }
      return real[process](ptr, ...args);
    };
  }
  for (const name of ['cix_portable_encode', 'cix_portable_decode']) {
    e[name] = (...args) => { state.calls++; if (state.throwBody) throw new Error('injected one-shot exception'); return real[name](...args); };
  }
  cix.e = e;
  state.balanced = () => allocations.size === 0 && handles.size === 0 && state.processAfterFree === 0;
  return state;
}
function sourceOf(bytes, fragment = 2) {
  let at = 0;
  return new ReadableStream({ pull(controller) { if (at === bytes.length) controller.close(); else { const end = Math.min(bytes.length, at + fragment); controller.enqueue(bytes.slice(at, end)); at = end; } } });
}
async function collect(stream) {
  const reader = stream.getReader(), chunks = []; let length = 0;
  try {
    for (;;) { const { value, done } = await reader.read(); if (done) break; chunks.push(value); length += value.length; assert(length <= 4096, 'test collector cap'); }
  } finally { reader.releaseLock(); }
  const bytes = new Uint8Array(length); let at = 0; for (const chunk of chunks) { bytes.set(chunk, at); at += chunk.length; } return bytes;
}
async function rejects(call) { let refused = false; try { await call(); } catch { refused = true; } assert(refused, 'expected refusal'); }
export async function runLifetime(wasmBytes) {
  const module = await WebAssembly.compile(wasmBytes);
  assert(WebAssembly.Module.imports(module).length === 0, 'portable module must not import host APIs');
  const checks = [];
  async function fresh(label, test) {
    const cix = await PortableCix.instantiate(wasmBytes), state = instrument(cix);
    await test(cix, state); assert(state.balanced(), label + ' leaked allocation/handle or used released handle'); checks.push(label);
  }
  for (const value of [-1, 1.5, Infinity, NaN, 2 ** 32, Number.MAX_SAFE_INTEGER]) {
    await fresh('u32 preflight ' + String(value), async (cix, state) => {
      const input = sourceOf(new Uint8Array([1, 2, 3]));
      await rejects(() => cix.encode(new Uint8Array([1]), value));
      await rejects(() => cix.decode(new Uint8Array([1]), value));
      await rejects(() => cix.alloc(value));
      await rejects(() => cix.encodeStream(input, { outputLimit: value }));
      await rejects(() => cix.decodeStream(input, { outputLimit: value, archiveLimit: 1024 }));
      await rejects(() => cix.decodeStream(input, { outputLimit: 3, archiveLimit: value }));
      await rejects(() => cix.encodeStream(input, { outputLimit: 1024, outputChunkSize: value }));
      assert(!input.locked && state.calls === 0, 'invalid bound acquired reader or entered WASM');
    });
  }
  await fresh('minimum stream bounds before effects', async (cix, state) => {
    const input = sourceOf(new Uint8Array());
    await rejects(() => cix.encodeStream(input, { outputLimit: 53 }));
    await rejects(() => cix.decodeStream(input, { outputLimit: 0, archiveLimit: 53 }));
    await rejects(() => cix.encodeStream(input, { outputLimit: 1024, outputChunkSize: 0 }));
    assert(!input.locked && state.calls === 0, 'invalid minimum bound entered WASM');
  });
  for (const thrown of [false, true]) {
    await fresh('one-shot second allocation failure ' + thrown, async (cix, state) => {
      state.failAllocAt = 2; state.throwAlloc = thrown;
      await rejects(() => cix.encode(new Uint8Array([1, 2, 3]), 1024));
    });
    for (const kind of ['encode', 'decode']) for (const allocation of [1, 2]) {
      await fresh(kind + ' stream allocation failure ' + allocation + '/' + thrown, async (cix, state) => {
        state.failAllocAt = allocation; state.throwAlloc = thrown;
        const input = sourceOf(new Uint8Array([1, 2, 3]));
        await rejects(() => cix[kind + 'Stream'](input, { outputLimit: 1024, archiveLimit: 1024 }));
        assert(!input.locked, 'construction failure retained reader');
      });
    }
  }
  for (const kind of ['encode', 'decode']) for (const thrown of [false, true]) {
    await fresh(kind + ' stream handle failure ' + thrown, async (cix, state) => {
      state.failConstructor = !thrown; state.throwConstructor = thrown;
      const input = sourceOf(new Uint8Array([1, 2, 3]));
      await rejects(() => cix[kind + 'Stream'](input, { outputLimit: 1024, archiveLimit: 1024 }));
      assert(!input.locked, 'handle failure retained reader');
    });
  }
  await fresh('one-shot body exception cleanup', async (cix, state) => { state.throwBody = true; await rejects(() => cix.encode(new Uint8Array([1, 2, 3]), 1024)); });
  await fresh('stream chunk allocation failure cleanup', async (cix, state) => {
    state.failAllocAt = 3;
    const input = sourceOf(new Uint8Array([1, 2, 3]));
    await rejects(() => collect(cix.encodeStream(input, { outputLimit: 1024 })));
    assert(!input.locked, 'chunk allocation error retained reader');
  });
  await fresh('source error preserves cleanup', async cix => {
    const input = new ReadableStream({ start(controller) { controller.error(new Error('injected source error')); } });
    await rejects(() => collect(cix.encodeStream(input, { outputLimit: 1024 })));
    assert(!input.locked, 'source error retained reader');
  });
  await fresh('codec error releases reader', async cix => {
    const input = sourceOf(new Uint8Array(54));
    await rejects(() => collect(cix.decodeStream(input, { outputLimit: 3, archiveLimit: 54 })));
    assert(!input.locked, 'codec error retained reader');
  });
  for (const kind of ['encode', 'decode']) {
    await fresh(kind + ' cancel during pending source read', async cix => {
      let cancelCount = 0, settlePull;
      const input = new ReadableStream({ pull() { return new Promise(resolve => { settlePull = resolve; }); }, cancel() { cancelCount++; settlePull?.(); } });
      const output = cix[kind + 'Stream'](input, { outputLimit: 1024, archiveLimit: 1024 }), reader = output.getReader();
      const pending = reader.read(); await Promise.resolve(); await Promise.resolve();
      await reader.cancel('lifetime test'); await pending; reader.releaseLock();
      assert(cancelCount === 1 && !input.locked, 'pending-read cancellation did not release reader exactly once');
    });
  }
  let finalArchive;
  for (const data of [new Uint8Array(), new Uint8Array([0, 255, 1, 2, 0, 17, 33])]) {
    await fresh('valid stream completion length ' + data.length, async cix => {
      const input = sourceOf(data), encoded = await collect(cix.encodeStream(input, { outputLimit: 1024, outputChunkSize: 7 }));
      assert(!input.locked, 'encoder completion retained reader');
      const archiveInput = sourceOf(encoded, 3), decoded = await collect(cix.decodeStream(archiveInput, { outputLimit: data.length, archiveLimit: encoded.length, outputChunkSize: 2 }));
      assert(!archiveInput.locked && decoded.length === data.length && decoded.every((b, i) => b === data[i]), 'valid actual WASM restoration mismatch/reader lock');
      finalArchive = Array.from(encoded);
    });
  }
  return { status: 'PASS', checks, count: checks.length, imports: [], scope: 'New u32/lifetime checks with actual WASM alloc/free/process. Failure injection wraps allocation/constructor calls; all successful underlying allocations and handles are real. No full portable/browser codec campaign.', finalArchive };
}
