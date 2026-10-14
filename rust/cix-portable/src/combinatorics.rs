//! Exact, interruptible combinatorial primitives for encoder-only rank paths.
//!
//! These keep the canonical `BigUint` results used by CIX.  The colex helper
//! advances adjacent binomial coefficients rather than rebuilding every term
//! from its factorial product.  Inputs from the encoders are increasing
//! positions; unordered input deliberately falls back to the definition so
//! callers retain its historical result.

cix_codec_primitives::combinatorics_items!();
