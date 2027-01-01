# Windows desktop distribution

**Approved scope.** Windows 11 x64 is the initial target. Evaluate Windows 10 before claiming support. Deliver a single offline-capable installer for standard user accounts, with the existing React UI in the default browser and FastAPI and SQLite on loopback. Keep the Git, Linux, macOS and Docker workflows supported.

## W1 — Native Windows source compatibility

- Verify Python 3.13 and 3.14 with the existing dependency pins. Test the real batch launchers from Explorer and PowerShell, including spaces, Unicode and another working directory.
- Exercise foreground and detached startup, browser launch, repeated launch, port and workspace conflicts, authenticated shutdown, stale runtime state and restart persistence.
- Verify NTFS attachment and recovery writes under a standard account. Exercise interrupted preparation, schema upgrades, recovery-point validation and backup restoration. Preserve durability checks.
- Add Windows x64 CI during W1 and run shared regressions on Linux and macOS. Use disposable checkouts, workspaces and ports. Record local and actual Windows evidence separately. See [W1 verification](windows-testing.md).

**Acceptance.** A clean Windows clone sets up and runs with either supported Python version. Launch, shutdown, restart, update and recovery checks pass on Windows. The CI workflow and local regression results are recorded. Any outstanding native checks remain pending. Stop at the W1 checkpoint before runtime packaging.

## W2 — Self-contained runtime

- Qualify the official CPython 3.14 x64 embeddable runtime with pinned binary wheels, SQLite, SSL, native extensions and actual application tests. Use 3.13 if it passes where 3.14 fails. Evaluate PyInstaller one-folder if the embeddable runtime fails qualification.
- Assemble the private runtime and prebuilt Vite assets with an allowlist, hashes and local resources. Adapt the launcher for instance reuse, readiness, browser launch and authenticated shutdown. Keep the default bind on loopback.
- Use Windows known folders. Store replaceable binaries under Local AppData Programs. Keep settings, runtime state, logs and the workspace in distinct locations under the product's separate Local AppData directory.
- Resolve Poppler provenance, corresponding source and notices, including dependent DLLs. Qualify an alternative against threshold fixtures if needed. Complete project and dependency licensing review before W3.

**Acceptance.** The unpackaged runtime passes clean Windows tests with no developer tools. Core workflows operate offline. The PDF extraction solution and redistribution requirements are documented. Repeated builds yield equivalent payload manifests. Package contents contain no study data or credentials.

## W3 — Installer and upgrades

- Use Inno Setup with a stable application ID and current-user privileges. Verify a staged replacement of a single application directory using interruption, repair and rollback tests. Adopt versioned directories and an activation mechanism only if simpler staging cannot meet the same guarantees.
- Support manual installer upgrades and preserve Git updates. Stop the correct process gracefully, validate staged files and disk space, and use verified recovery points before migrating. Keep application rollback and schema compatibility checks separate.
- Support portable backup and restore and verified copying of a stopped Git workspace at either a current or supported historical schema. Preserve the original and migrate only the copy. Keep study records, attachments, backups and preferences on uninstall.

**Acceptance.** Offline install, repair, upgrade, interrupted update recovery, incompatible downgrade rejection, Git migration, uninstall and reinstall pass as a standard Windows user with disposable data. Document the evidence for the upgrade layout.

## W4 — Verification and release readiness

- Generate a candidate in Windows CI using pinned tools and dependencies, read-only build permissions, an inventory of redistributed components, notices, checksums and provenance. Compare unsigned payloads across builds.
- Validate clean Windows installation and the full lifecycle, offline use, browsers, Unicode paths, recovery on NTFS and shared-platform regressions.
- Permit unsigned limited previews. Document unknown-publisher warnings, SmartScreen reputation, managed-device restrictions and antivirus false positives. Retain optional Authenticode signing and timestamping. Paid signing is outside the approved work.

**Acceptance.** Native tests and reproducibility checks pass, unsigned preview limitations and recovery instructions are documented, and distribution artefacts are ready for the user's release decision. The user handles integration and publication.
