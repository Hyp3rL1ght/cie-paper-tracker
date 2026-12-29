# Using the desktop tracker

| Tab | What you can do |
| --- | --- |
| Dashboard | See study activity and recent results. |
| Papers | Add papers, review attempts and attach local PDFs. |
| Mark paper | Start an attempt, enter marks or resume a draft. |
| Topics | Review performance by syllabus topic. |
| Analytics | See trends, grade summaries and the mistake journal. |
| Error Log | Review questions with lost marks or notes, filter them and export a report. |
| Settings | Manage syllabuses, thresholds, backup and data transfer. |

## Mark your first paper

First, [enable your subjects](../README.md#enable-your-subjects-on-first-launch). New workspaces start empty. When you save a supported subject, its syllabus setup opens in Settings.

1. Choose **Papers → Add paper**. Select a configured component or enter the subject, component number, variant and stage from your paper. Enter its exam year and session.
2. Choose **New attempt**. For quick marking, enter total earned and maximum marks. Detailed marking calculates the total from question rows. Partial tracking uses a separate overall total and displays question coverage. Entering a zero records a scored response. A blank earned mark can stay in a draft.
3. Optionally populate or create topics in **Settings** and select a **Primary topic** for each question. Add an error type or a note while marking. The journal in Analytics lets you resolve mistakes.
4. Wait for **Draft saved** or use **Save draft**. Resume from **Mark paper**. Mode changes preserve entered values. Only the selected mode contributes to calculations.
5. Choose **Complete attempt** to include the result in analytics. The completion date defaults to the current local date and can be set manually. Open the paper to edit an attempt, add a retake or attach a local PDF. Each attachment has a 20 MiB limit.
6. Use **Fetch Cambridge thresholds** in the paper detail or marking form to look up the exact component. You can also enter boundaries manually in the paper detail or **Settings → Grade thresholds**. Adding verified boundaries updates grades for existing attempts.

Topical practice uses a source paper and its component for context. Choose **Topical practice** in the marking form, then select that attempt type in Analytics or Topics to review it separately.

### Populate syllabus topics

Open **Settings → Subjects → Set up syllabus**, choose the exam year, stage and paper combination, then preview and apply. Mathematics and Further Mathematics use the topics directly beneath each selected paper heading. Their subtopic labels omit numbering and use the paper heading to distinguish repeated titles. Physics and Chemistry use main theory topics and the official practical skill headings for Papers 3 and 5. Computer Science uses main topics. Where a possible match needs review, choose the existing topic to link or leave it for later.

In marking, **Primary topic** offers all populated topics for the subject's edition in syllabus order, grouped under their headings where applicable. It uses the paper's exam year when it matches a populated edition and falls back to the nearest configured edition for older papers. Custom topics, Untagged and the question's saved tag are also available.

Previously populated subtopics and generic paper headings appear under **Historical syllabus tags** in Settings when they are outside the current topic list. Their question assignments stay intact. Topics and Analytics roll older subtopic marks into their parent topic where applicable. Marks tagged only to a paper heading appear separately as historical component tags. Run syllabus setup again to add missing topics for your chosen papers.

The bundled catalogue is available offline. It covers 2028 in all nine standard subjects and covers other verified years depending on the subject. Biology, Economics, Business and Psychology also offer subtopic tags, full A Level setup and optional paper variant setup. [See the covered editions and paper marks.](additional-subjects.md) You can add topics for other syllabus versions in **Settings → Syllabus topics**. Full JSON backups include syllabus selections and links. CSV carries topic records and marking tags. Use a current desktop build to restore a backup with catalogue metadata.

Syllabus selections and topic links require SQLite schema 5. See [desktop workspace upgrades](workspaces.md#upgrade-a-desktop-workspace-schema) and [the copy workflow](workspaces.md#migrate-an-older-native-workspace).

## Cambridge threshold retrieval

Use **Fetch Cambridge thresholds** for an individual paper. To look up missing thresholds automatically when opening a full-paper attempt, enable the checkbox in **Settings → Grade thresholds**. Automatic lookup starts off, and the preference is stored in the current browser. Marking, saves and completion work independently of the lookup.

The server matches Cambridge’s official [AS & A Level grade threshold index](https://www.cambridgeinternational.org/programmes-and-qualifications/cambridge-advanced/cambridge-international-as-and-a-levels/grade-threshold-tables/) by syllabus and exam series, then checks the PDF’s identity and exact component row. It stores the source, page, A–E boundaries and raw maximum in SQLite, and includes them in backups and record CSV exports. A saved verified set works offline and updates the marking form, previously recorded results and grade statistics. An existing threshold set is preserved. Review an unverified set from Settings before using it.

When a document or component row is unavailable, ambiguous or unreadable, the app shows the lookup result and links to the official source when available. In the paper detail, choose **Review and enter boundaries** to fill in and confirm the raw values from the PDF. Manual entry and threshold CSV import remain available. Automatic parsing supports text-based PDFs with a recognisable component table. A native installation needs `pdftotext` from Poppler for PDF parsing. Docker installs it during build. The tracker leaves the grade as N/A while waiting for verified boundaries.

## Question notes and Error Log

In **Mark paper**, choose Detailed or Partial tracking and expand **Notes** under any question or subquestion. Enter up to 4,000 characters of plain text, including line breaks. Drafts autosave. On a completed attempt, choose **Save changes** after editing or clearing a note.

Open **Error Log** to review questions that lost marks or have notes, including questions from saved drafts and retakes. A question appears if its recorded score is below the maximum, or if it has a note. Blank marks stay unmarked. A note can appear even when the question earned full marks. Filter by subject, topic, component and variant, error type, or whether an entry has a note. Search matches the original note text.

Topic sections follow syllabus order. Custom topics follow the catalogue topics for their subject, and untagged entries appear at the end. Historical syllabus tags use the same topic grouping as Analytics. Click the paper reference to open that attempt. Each question contributes at most one entry. If you switch an attempt to Quick totals, its saved question entries remain visible in the log. Switch back to Detailed or Partial tracking to edit them.

**Error type** is optional. Choose a preset, use **Other** for a custom label, or choose **Unclassified** to clear it. Legacy custom values open under **Other** with their text intact. In Error Log, the **Other** filter includes all custom labels.

### Write equations in question notes

Expand **Notes** in Detailed or Partial marking mode. Type inline math as `$x^2$` and display math as `$$\frac{a}{b}$$`. Use **Preview** to check the result and **Edit** to return to the plain-text field. **LaTeX help** lists examples offline, including matrices, integrals and chemical notation such as `\ce{2 H2 + O2 -> 2 H2O}`. Keep inline delimiters adjacent to the expression. Prices such as `$5.50` stay literal. You can also write `\$` to explicitly escape a dollar sign.

The Error Log renders equations and searches the original note text. Notes autosave and back up as plain text. Unmatched delimiters stay literal, and invalid expressions, unavailable glyphs and expressions beyond the rendering limits appear with their source and a rendering message. Advanced commands that require HTML, a network fetch or a user-defined macro package are unavailable. [MathJax supported commands](https://docs.mathjax.org/en/stable/input/tex/macros/index.html)

### Export the Error Log

Choose **Export**, then PDF or Markdown. **Current filtered results** applies the page filters. **Entire selected subject** requires a subject on the page and exports all its entries. **All subjects** exports the workspace grouped by subject. The two broader scopes ignore the page filters. The export dialog's summary and notes-only options apply to every scope. Check the unique entry count and choose **Download**. Exports use the current saved data and leave the study workspace untouched.

Both formats share topic ordering, retake identification and statistics. Untagged questions appear last under each subject, and the represented-topic count excludes untagged questions. Total marks lost uses recorded, valid marks. PDF output is A4 portrait with page numbers. Markdown exports preserve raw LaTeX with its dollar delimiters for editing and rendering in apps such as Obsidian. Notes without equations retain the literal-text blocks.

PDF generation uses [pdfmake 0.3.16](https://github.com/bpampuch/pdfmake/releases/tag/0.3.16) and bundled DejaVu Sans fonts. The app and PDF share the lazy-loaded MathJax 4.1.3 SVG renderer and matching mhchem font extension. PDF equations are vectors. Long display equations break at supported operators or scale to fit the page. PDF equation paths remain sharp when zoomed. Ordinary text remains selectable. The PDF text font covers Latin, Greek, Cyrillic and many mathematical symbols. Characters outside its coverage are displayed as Unicode code points in the PDF. Markdown retains the original characters.

Question notes and error types use the existing attempt format. Full backups preserve both and the syllabus links. Run the normal [desktop update](../README.md#update-an-existing-git-installation) to install the pinned frontend dependency and rebuild. There is no database migration for this feature. On a system with no npm cache, the update needs internet access for the dependency install. Exports work offline after the update.

To test these features in a separate workspace, follow the [macOS preview checklist](development.md#macos-preview-checklist).

## Calculation conventions

- Dashboard counts completed full-paper attempts, including retakes. Its average score is the arithmetic mean of individual, unrounded percentages. Display rounds to one decimal place.
- Grades use the highest available A–E boundary met by raw earned marks. Below all supplied boundaries the grade is U. The threshold set belongs to a single syllabus, year, session and component/variant. Missing or unverified sets and topical practice yield N/A. If the threshold set includes an official raw maximum, the recorded maximum must match it for a grade.
- Average component grade maps U, E, D, C, B, A to 0 through 5, averages known grades and rounds to the nearest integer with halves rounded up. This is a descriptive summary. Qualification grades, A* and qualification weighting are outside the tracker’s scope.
- Trends use local completion dates. The analytics rolling mean uses up to five consecutive filtered attempts, ordered by date and insertion order within the same day. The activity grid ends today and covers the last 112 days. Each cell has a date and count on hover.
- Topic accuracy divides total tagged earned marks by total tagged possible marks. Coverage divides tagged possible marks by all possible marks in the selection. Revision priorities rank marks lost first, then lower accuracy. Question counts and history show the sample behind each result.
- Library status and grade filters can match any single attempt on a paper. The latest result column always summarizes the latest attempt.
