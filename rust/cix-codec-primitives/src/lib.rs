//! Shared source items for the native and portable CIX codecs.
//!
//! Instantiate each macro in its corresponding consumer module. The expanded
//! items retain consumer-relative `crate::rank`, `crate::combinatorics` and
//! `crate::limits` paths; consumers own their state and budget policy.

mod adaptive;
mod combinatorics;
mod rank;
