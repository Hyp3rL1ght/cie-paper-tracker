# CIE Past Paper Tracker — Product specification

## Goal
Build a complete single-user, local-first Cambridge International A-level past paper tracker. Prioritize fast daily use, accurate calculations, durable data and a polished interface. No cloud account or paid API required.

## Design
Use references/dashboard.png and references/idea-board.png as the primary visual references. They are mockups, not factual data or exact layout requirements. Build separate pages with a consistent desktop sidebar, responsive mobile navigation, rounded cards, subtle borders, restrained gradients and a cozy midnight aesthetic. Include a small sleeping-cat illustration, moon and sparse stars as noninteractive decoration. Use locally bundled fonts or system fallbacks; Inter and JetBrains Mono are preferred. Avoid excessive purple, bright glows and distracting motion. Respect reduced-motion settings and accessible contrast.

Suggested CSS tokens: background #141623, surface #1D2031, raised #292D43, teal #397B80, blue #79A6C9, green #83BCA5, peach #E6B18E, rose #C58DA5, lavender #A49BC9. Use readable light text and muted secondary text. Use Lucide icons. Keep desktop layouts spacious and mobile layouts usable.

## Subjects
Seed editable subjects: Mathematics 9709, Physics 9702, Chemistry 9701, Further Mathematics 9231, Computer Science 9618. Support AS/A2 and configurable components, variants and syllabus-version-specific topic lists. Do not assume every component or variant exists in every session. Allow custom subjects and topics. Never treat mockup codes or marks as authoritative.

## Pages and workflows
### Dashboard
Three primary cards: completed full-paper attempts, average percentage, average component grade. Subject and date filters; performance trend by completion date; recent attempts; activity heatmap; optional exam countdowns configured by user. Show useful empty states, not fake results. Topic summaries may be secondary, not primary cards.

### Papers
Searchable paper library with filters for subject, year, session (Feb/Mar, May/Jun, Oct/Nov), component, variant, stage, status and grade. Add, edit and delete papers and attempts with confirmation for destructive actions. Support multiple attempts of one paper and comparison between retakes. Optional local PDF attachments for question papers, mark schemes and completed work; do not bundle copyrighted papers. Paper detail shows metadata, results, question breakdown and mistakes.

### Mark paper
Quick entry of total earned and maximum marks, or detailed question/subquestion entry with labels such as 2(a)(i), earned/max marks, optional topic and mistake notes. Provide fast keyboard navigation, add/remove rows, draft autosave with visible save status, explicit completion and editing. Distinguish blank marks from zero. Validate finite nonnegative marks and earned <= maximum; require positive maximum for completed attempts. Detailed completed attempts must reconcile question totals with paper totals; partial question tracking may be explicitly enabled with a separately entered overall total and coverage indicator. Never silently overwrite marks when switching modes. Support optional duration and notes. Show live score and grade when thresholds are available.

### Topics
Filter by subject, component and date. Show topic accuracy (sum earned / sum possible for tagged questions), marks lost, sample size and question history. Untagged marks excluded from topic metrics; show coverage. Use one primary topic per scored row to avoid double counting. Optional secondary tags are descriptive only. Show revision priorities using marks lost and accuracy with sample sizes, not unsupported mastery claims.

### Analytics
Performance trends, rolling averages (document window), grade distribution, component breakdown, retake comparisons, activity heatmap and marks lost by topic. Filter by subject, component, date and attempt type. Default to completed full-paper attempts; clearly label whether retakes are included. Topical practice tracked separately and never assigned official component grades. Mistake journal supports conceptual errors, careless errors, time management and custom categories, with notes and resolved status. No fabricated analytics or misleading charts.

### Settings
Manage subjects, topics, components, exam dates, thresholds, backup/restore, CSV import/export and optional hosting settings. Provide validation and import preview, duplicate handling and clear errors. Backup includes database and attachments; restore validates format and creates a pre-restore backup. Document CSV limitations and provide a full-fidelity backup format.

## Grading and calculations
Use raw component thresholds matching syllabus, year, session and exact component/variant. Store source URL or document reference, provenance and verification status. Support manual entry and local import of official threshold data. Optional automated retrieval/parsing must be verified before use; never invent thresholds, silently substitute another variant or block the core app on network access. Unknown grades display N/A. Use highest grade whose threshold is met; support unavailable grades and U. Individual component grades are not qualification grades. Do not infer A* component grades or overall AS/A-level grades from individual paper percentages. If qualification grading is implemented, require correct option codes, official weighting and complete matching thresholds; otherwise explicitly omit it. Average grade is a descriptive ordinal summary of known component grades only, with documented mapping and rounding, not a predicted qualification grade. Average score defaults to arithmetic mean of completed attempt percentages; label it. Exclude drafts and missing values. Compute percentages before display rounding. Activity uses local completion dates, not exam session dates.

## Architecture and persistence
React + TypeScript + Vite; Tailwind CSS, shadcn/ui where appropriate, Recharts, Lucide. FastAPI backend with SQLite and migrations. Use a same-origin production deployment with built frontend served by backend or reverse proxy. Docker Compose, persistent host data directory or documented volume, one-command startup at http://localhost:8080. Bind to loopback by default. Optional authenticated LAN access is secondary; never expose publicly by default or require router port forwarding. Core functionality works without internet after installation. Store all personal data locally, not in Git or external telemetry.

Suggested entities: subjects, components, topics, papers (unique syllabus/session/year/component), attempts (paper FK, status, dates, scores, mode, notes), question_results, mistake_entries, thresholds (paper identity and grade boundaries), attachments, settings and exam_dates. Support topical attempts without pretending they are official papers. Use foreign keys, transactions, constraints and migrations; document deletion behavior. Store attachments outside source directories with safe generated names and validated paths.

## Acceptance criteria
Fresh installation starts with documented commands; all six pages function; real data persists across reloads and container restarts; drafts resume; retakes work; grading uses verified matching thresholds or N/A; analytics reconcile with recorded marks; import/export and backup/restore work; desktop and mobile layouts are usable; no personal data is committed. Provide tests and a README. No mandatory AI, accounts, multiplayer, gamification or cloud services.
