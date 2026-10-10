# CIX codec primitives

This first-party source package owns the arithmetic, combinatorial and adaptive
codec bodies shared by `cix-native` and `cix-portable`. It exports the item
macros `rank_items!`, `combinatorics_items!` and `adaptive_items!`; consumers
instantiate them inside their existing `rank`, `combinatorics` and `adaptive`
modules. The expanded definitions belong to each consumer namespace.

Consumers provide their existing `crate::limits` facade and `num-bigint` and
`num-traits` dependencies. Native cancellation, interruption and context
budgets remain separate from the portable deadline facade. This package has
no registry dependencies or runtime budget state. Macro expansion preserves
the shared algorithm bodies, public types and polling sites.

The source exporter retains this package beside both consumers under `rust/`,
so their `../cix-codec-primitives` manifest dependencies resolve in the exported
workspace. The copied `LICENSE` retains the existing CIX-authored licence
scope and third-party declarations. Existing registry notices remain in the
native source distribution.
