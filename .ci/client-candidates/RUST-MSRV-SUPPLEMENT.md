# Minimum-runtime supplement

This supplements, and does not replace or turn green, the failed native Rust1.71 all-feature jobs in run46928484108. The unmodified base requires actix-web>=4.9.0 for the Actix feature; official4.9.0 metadata declares Rust1.72, so that feature already cannot satisfy the workspace declaration of1.71.0. The two candidate changes affect core token lookup and Axum nesting, not Actix.

The supplied untracked Cargo.lock was generated from the unmodified base with modern Cargo's documented resolver.incompatible-rust-versions=fallback setting. Package manifests and allowed version ranges are unchanged. The same lock is supplied to the base and both candidates; Cargo1.71 itself compiles and executes the affected library with Axum enabled and --locked. Two existing Admin-dependent tests are explicitly excluded. Other features/platforms and complete Admin/Gateway integration are not claimed. No ignore-rust-version or dependency-source patches are used.

Sources: https://doc.rust-lang.org/cargo/reference/config.html#resolverincompatible-rust-versions ; https://doc.rust-lang.org/cargo/reference/rust-version.html ; https://docs.rs/crate/actix-web/4.9.0 .
