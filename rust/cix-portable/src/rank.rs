//! Exact CIX type-class rank coding used by CIXG1 composition substreams.
//!
//! Combinatorial ranks are arbitrary precision. The 1024-symbol tiles used by
//! CIXG1 can produce ranks thousands of bits wide; converting them to machine
//! integers would silently corrupt archives.

cix_codec_primitives::rank_items!();
