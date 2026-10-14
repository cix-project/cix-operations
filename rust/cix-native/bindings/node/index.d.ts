/** Type declarations for the installed native CIX Node-API add-on (N-API 8). */
export interface Options {
  /** Compression profile: 1, 2, or 3; supplied as a non-negative JavaScript safe-integer number. */
  profile?: number;
  /** Native worker count; a positive JavaScript safe-integer number. */
  workers?: number;
  /** Maximum emitted bytes; a non-negative JavaScript safe-integer number. */
  outputLimit?: number;
  /** Maximum native buffer budget; a non-negative JavaScript safe-integer number. */
  memoryLimit?: number;
}

/** Native stream state values returned by the installed CIXG1 ABI. */
export type StreamState = 1 | 2 | 3;
export interface StreamProgress {
  /** A newly allocated Node Buffer containing this call's emitted bytes. */
  data: Buffer;
  /** Number of input bytes consumed in this call. */
  consumed: number;
  /** Number of bytes in `data`. */
  produced: number;
  state: StreamState;
}

/** Complete-buffer native operations. Inputs must be Node Buffers, not generic Uint8Arrays or bigint lengths. */
export class Context {
  constructor(options?: Options);
  encode(input: Buffer): Buffer;
  decode(input: Buffer): Buffer;
  /** Idempotently releases the installed-SDK context. */
  dispose(): void;
}

/** Shared installed CIXG1 stream operations. All capacities are JavaScript safe-integer numbers. */
export interface Stream {
  process(input: Buffer, capacity: number): StreamProgress;
  finish(capacity: number): StreamProgress;
  reset(): void;
  /** Fences later add-on calls; it cannot interrupt a call already executing. */
  cancel(): void;
  /** Idempotently releases the installed-SDK stream. */
  dispose(): void;
}
export class Encoder implements Stream {
  constructor(options?: Options);
  process(input: Buffer, capacity: number): StreamProgress;
  finish(capacity: number): StreamProgress;
  reset(): void;
  cancel(): void;
  dispose(): void;
  flush(capacity: number): StreamProgress;
}
export class Decoder implements Stream {
  constructor(options?: Options);
  process(input: Buffer, capacity: number): StreamProgress;
  finish(capacity: number): StreamProgress;
  reset(): void;
  cancel(): void;
  dispose(): void;
  /** Present on the native prototype but rejects because decoder streams cannot flush. */
  flush(capacity: number): StreamProgress;
}

/**
 * Owned scalar snapshot from the linked native complete-buffer capability ABI.
 * This describes decoder families, not every archive variant or CIXW1/full-engine
 * support. Standard formats use the separate selected-format buffer API.
 * It does not qualify HTTP/gRPC/endpoints, Go Decode, providers, targets, rights,
 * or hard RSS/deadline/cancellation guarantees.
 */
export interface NativeBufferCapabilities {
  /** Unsigned 32-bit Number; the capability layout version, independent of archives. */
  abiVersion: number;
  /** Unsigned 32-bit Number; size of the native v1 prefix in bytes. */
  structSize: number;
  /** Raw unsigned 64-bit BigInt; unknown bits are preserved. */
  cixDecodeFamilies: bigint;
  /** Raw unsigned 64-bit BigInt; bit (CIX_FORMAT_* - 1), not Context.decode support. */
  standardDecodeFormats: bigint;
  /** Raw unsigned 64-bit BigInt; unknown bits and bit 63 are preserved. */
  executionFlags: bigint;
  /** Unsigned 32-bit Number copied from native, not a host parallelism promise. */
  defaultWorkers: number;
  /** Unsigned 32-bit Number copied without interpretation or zero enforcement. */
  reserved: number;
}

/**
 * Query once without a Context, Encoder, Decoder, input or provider acquisition.
 * Native failures throw an Error with code ERR_CIX_CAPABILITIES_NATIVE and a
 * numeric nativeStatus (including unknown values). Malformed successful ABI/size
 * results throw ERR_CIX_CAPABILITIES_LAYOUT without a nativeStatus field.
 * Node-API failures preserve a pending exception when present; otherwise the
 * wrapper attempts ERR_CIX_CAPABILITIES_NODE_API and returns no result on failure.
 * Requires the real capability-query export and a Node-API 8 / BigInt runtime;
 * source declarations alone do not establish installed/runtime qualification.
 */
export function nativeCapabilities(): NativeBufferCapabilities;
