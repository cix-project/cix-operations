//! Pure-Rust, bounded CIXG1 subset for WebAssembly and other restricted hosts.
//!
//! This crate writes ordinary `CIXG1` frames.  It deliberately supports only
//! raw, RLE, and route-2 composition/range substreams; it is not the native
//! portfolio selector and it never loads a library or starts a process.

mod cixg1;
mod limits;
mod wasm;

// Instantiate the single shared codec source inside the existing namespaces.
// Expanded items retain this crate's own limits facade and byte-compatible
// arithmetic/rank semantics.
pub mod adaptive;
pub mod combinatorics;
pub mod rank;

pub use cixg1::{
    decode, encode, DecodeConfig, EncodeConfig, Error, Progress, StreamDecoder, StreamEncoder,
    StreamState,
};
