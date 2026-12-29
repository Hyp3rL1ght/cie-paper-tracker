# CIE Paper Tracker · Desktop Preview 2

- Adds Biology (9700), Economics (9708), Business (9609) and Psychology (9990), bringing the bundled syllabus catalogue to nine subjects. Choose your exam year and papers to populate topics. The four new subjects include official paper marks, weightings and a starter list of published variants.
- New workspaces start empty. Choose **Settings → Subjects → Add subject** to enable the subjects you study. Existing workspaces keep their subjects, syllabus selections, papers, marks, notes and PDFs. No database migration is required.
- Improves grade threshold extraction for official PDFs where the text extractor splits a word in the heading. Grades still use verified raw thresholds for individual papers. Overall AS and A Level qualification grades and carry-forward calculations are outside the tracker’s grading model.

[Installation, first launch and Git update instructions](../README.md) · [Subject coverage and sources](additional-subjects.md)

## Verification and known limits

- Linux Firefox testing covered subject setup, the new subjects, threshold lookup, grading, Analytics, Error Log, PDF and Markdown exports, updates, and restart persistence.
- Preview 1 passed native macOS smoke tests. Native macOS verification of the new subjects and native Windows verification are pending.
- Source ZIP installation was checked on Linux. Independent macOS ZIP verification is pending.
- At least one February/March 2026 paper failed automatic threshold extraction during earlier macOS testing. The cause is unconfirmed. [Manual threshold entry](desktop-guide.md#cambridge-threshold-retrieval)
- The existing Android pairing rollback test failure remains open. Android development is paused at Stage 8.3.
