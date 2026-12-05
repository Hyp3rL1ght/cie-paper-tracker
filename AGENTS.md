# Instructions for Codex

Read SPEC.md and inspect both images in references/ before implementation. SPEC.md governs functionality; images govern aesthetic direction, not exam facts. Build the actual working application, not just a mockup or a plan.

## Workflow
1. Inspect the repository and existing files. Preserve the references and user work. Briefly outline the implementation and proceed without waiting for routine decisions.
2. Scaffold frontend, backend, database migrations and deployment. Choose compatible stable dependencies, pin or lock versions, and document choices. Avoid unnecessary services.
3. Implement persistent CRUD, marking, grading, topics, analytics, settings and backup workflows. Connect every advertised control to real behavior. Use explicit empty, loading and error states.
4. Apply the reference aesthetic throughout. Check desktop and narrow mobile layouts. Use original simple SVG decoration for the sleeping cat if needed. No external runtime font or image requests.
5. Run tests, lint, type checks and production build. Where environment permits, start the app and exercise real workflows using temporary test data, including restart persistence. Inspect screenshots if browser tooling is available. Do not claim checks you could not run.
6. Finish with a concise report of implemented features, commands, test results, known limitations and any remaining work. Update README with exact startup, shutdown, update, backup and restore instructions.

## Engineering constraints
- Use React/TypeScript/Vite and FastAPI/SQLite with Docker Compose unless a concrete incompatibility requires a documented alternative.
- Default to localhost:8080; publish ports on 127.0.0.1 only. Do not expose to LAN or internet automatically. Optional LAN mode must be explicit and authenticated, with documented security limitations.
- Keep database, attachments, backups, secrets and generated files out of Git. Extend .gitignore as needed. Never commit personal data or credentials. No telemetry or external API calls by default.
- Validate inputs on the server as well as client. Use parameterized queries/ORM, safe file handling, transactions, migrations and restrictive same-origin defaults. Protect destructive actions and imports/restores. Do not run destructive commands against existing user data.
- Do not fabricate Cambridge thresholds, topic mappings or paper metadata. Manual verified threshold entry/import is required; automated retrieval is best effort and must not block delivery. Missing thresholds mean N/A.
- Test boundary marks, missing thresholds, variant mismatch, drafts, partial marking, retakes, topic aggregation, grade summaries, invalid inputs, CSV round trips and backup/restore. Use isolated test databases.
- Prioritize simple, maintainable code and reliable core workflows over elaborate abstractions. Keep the app usable offline after setup.
- Ask before actions requiring elevated privileges, destructive changes, public exposure, paid services or changes outside the repository. Do not push to GitHub without explicit user approval. Do not bypass sandbox or approval controls.
- If a feature cannot be implemented or verified, report it accurately rather than leaving a misleading working-looking placeholder. Keep a short checklist of remaining work.

## Definition of done
A user can start the app using documented commands, log and mark a real paper, see correct analytics and grades (or N/A), restart without losing data, export and restore backups, and navigate the polished reference-inspired interface. Tests and build results are reported honestly.
