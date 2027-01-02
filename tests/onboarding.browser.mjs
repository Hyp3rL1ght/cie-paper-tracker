// Run after npm run build. Set PLAYWRIGHT_MODULE to an installed Playwright package.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { randomUUID } from "node:crypto";
import { once } from "node:events";
import { mkdtemp, mkdir, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { delimiter, join, resolve } from "node:path";

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || "playwright");
const testRoot = await mkdtemp(join(tmpdir(), "cie-onboarding-browser-"));
const workspace = join(testRoot, "as-level-workspace");
const viewports = [
  ["desktop", { width: 1536, height: 960 }],
  ["laptop", { width: 1024, height: 600 }],
  ["narrow", { width: 390, height: 700 }],
];
const buildRoot = process.env.TRACKER_BUILD_ROOT;
const python = resolve(process.env.TRACKER_PYTHON || ".venv/bin/python");
const screenshotDir = process.env.ONBOARDING_SCREENSHOTS;
let server;
let browser;

async function startServer(data = workspace) {
  server = spawn(python,
    ["-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", "0"], {
      cwd: buildRoot || process.cwd(),
      env: { ...process.env, TRACKER_DATA: data,
        TRACKER_APPEARANCE_FILE: join(testRoot, "app-config", "appearance"),
        PYTHONPATH: [process.cwd(), process.env.PYTHONPATH].filter(Boolean).join(delimiter) },
      stdio: ["ignore", "ignore", "pipe"],
    });
  return new Promise((resolve, reject) => {
    const timeout = setTimeout(() => reject(Error("Tracker did not start")), 10000);
    server.once("error", reject);
    server.once("exit", code => {
      clearTimeout(timeout);
      reject(Error(`Tracker stopped early (${code})`));
    });
    server.stderr.setEncoding("utf8").on("data", message => {
      const url = message.match(/http:\/\/127\.0\.0\.1:\d+/)?.[0];
      if (url) {
        clearTimeout(timeout);
        resolve(url);
      }
    });
  });
}

async function stopServer() {
  if (!server?.pid || server.exitCode !== null || server.signalCode !== null) return;
  const exited = once(server, "exit");
  server.kill();
  await exited;
}

async function screenshot(page, name) {
  if (!screenshotDir) return;
  await mkdir(screenshotDir, { recursive: true });
  await page.screenshot({ path: join(screenshotDir, name + ".png"), animations: "disabled" });
}

async function phaseBounds(page) {
  const dialog = await page.getByRole("dialog").boundingBox();
  const rail = await page.getByLabel("Setup progress").boundingBox();
  const { width, height } = page.viewportSize();
  assert(dialog && rail);
  assert(dialog.x >= 0 && dialog.y >= 0);
  assert(dialog.x + dialog.width <= width && dialog.y + dialog.height <= height);
  assert(rail.x > dialog.x && rail.x + rail.width <= dialog.x + dialog.width);
  return { dialog, rail };
}

async function chooseAppearance(page, scope, name) {
  const radio = scope.getByRole("radio", { name, exact: true });
  if (await radio.isChecked()) return;
  const saved = page.waitForResponse(response => response.url().endsWith("/api/appearance"));
  await scope.locator(".appearanceCard").filter({ has: page.getByRole("radio", { name, exact: true }) }).click();
  assert(await radio.isChecked());
  assert((await saved).ok());
}

const continueSetup = dialog => dialog.getByRole("button", { name: "Continue", exact: true }).click();
const waitForPage = (page, name) => page.getByRole("heading", { name, exact: true, level: 1 }).waitFor();
const tab = (page, name) => page.getByRole("tab", { name, exact: true });
const noPageOverflow = page => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);

try {
  let url = await startServer();
  browser = await chromium.launch();
  for (const [name, viewport] of viewports) {
    const page = await browser.newPage({ viewport, colorScheme: "light" });
    page.setDefaultTimeout(5000);
    await page.clock.setFixedTime(new Date(2027, 5, 1));
    await page.goto(url);
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("heading", { name: "Make it yours" }).waitFor();
    assert.equal(await dialog.getByText("Step 1 of 4").count(), 1);
    assert(await dialog.getByRole("radio", { name: "Dark" }).isChecked());
    const appearanceBounds = await phaseBounds(page);
    if (name === "desktop") await screenshot(page, "onboarding-appearance-dark");
    const dark = await dialog.evaluate(el => getComputedStyle(el).backgroundColor);
    await chooseAppearance(page, dialog, "Light");
    const light = await dialog.evaluate(el => getComputedStyle(el).backgroundColor);
    assert.notEqual(light, dark);
    const brightDashboard = await page.locator("html").evaluate(el => getComputedStyle(el).backgroundColor);
    if (name === "desktop") await screenshot(page, "onboarding-appearance-light");
    await continueSetup(dialog);
    assert.deepEqual(await phaseBounds(page), appearanceBounds);
    await dialog.getByRole("button", { name: "Back", exact: true }).click();
    assert(await dialog.getByRole("radio", { name: "Light" }).isChecked());
    await chooseAppearance(page, dialog, "System");
    assert.equal(await dialog.evaluate(el => getComputedStyle(el).backgroundColor), light);
    await page.emulateMedia({ colorScheme: "dark" });
    await page.waitForFunction(color => getComputedStyle(document.querySelector("dialog")).backgroundColor === color, dark);
    assert.notEqual(await page.locator("html").evaluate(el => getComputedStyle(el).backgroundColor), brightDashboard);
    await chooseAppearance(page, dialog, "Dark");
    await continueSetup(dialog);
    const subjects = dialog.locator("button[aria-pressed]");
    const next = dialog.getByRole("button", { name: "Continue" });
    await subjects.first().waitFor();
    assert.equal(await subjects.count(), 9);
    assert(await next.isDisabled());
    assert.equal(await dialog.evaluate(el => getComputedStyle(el).colorScheme), "dark");
    await dialog.getByRole("heading", { name: "Choose your subjects" }).focus();
    await page.keyboard.press("Tab");
    assert(await subjects.first().evaluate(el => el === document.activeElement && el.matches(":focus-visible")));
    await page.keyboard.press("Space");
    const math = dialog.getByRole("button", { name: "Mathematics 9709", exact: true });
    assert.equal(await math.getAttribute("aria-pressed"), "true");
    await page.keyboard.press("Space");
    assert(await next.isDisabled());
    await math.click();
    await dialog.getByRole("button", { name: "Further Mathematics 9231", exact: true }).click();
    await dialog.getByRole("button", { name: "Physics 9702", exact: true }).click();
    assert.equal(await dialog.getByText("3 subjects selected").count(), 1);
    const layout = await phaseBounds(page);
    await screenshot(page, `${name}-1-subjects`);
    await next.click();
    assert.deepEqual(await phaseBounds(page), layout);
    const year = dialog.getByLabel("Examination year");
    const stage = dialog.getByLabel("Qualification or pathway");
    const combination = dialog.getByLabel("Paper combination");
    await year.selectOption("2027");
    await stage.selectOption("A");
    await combination.selectOption("1,3,5,6");
    await dialog.getByLabel("Examination series").selectOption("Feb/Mar");
    await dialog.getByRole("button", { name: "Next subject" }).click();
    await year.selectOption("2028");
    await stage.selectOption("A2");
    await combination.selectOption("2,4");
    assert.match(await dialog.getByText(/carry forward the AS result/).textContent(), /Paper 1 \+ Paper 3/);
    assert.equal(await dialog.getByRole("option", { name: "Feb/Mar (India)" }).count(), 0);
    await screenshot(page, `${name}-2-configure`);
    await dialog.getByRole("button", { name: "Next subject" }).click();
    await year.selectOption("2027");
    assert.equal(await dialog.getByRole("checkbox", { name: /Paper 3 · Advanced Practical Skills/ }).isChecked(), false);
    await dialog.getByRole("button", { name: "Back", exact: true }).click();
    assert.equal(await year.inputValue(), "2028");
    assert.equal(await stage.inputValue(), "A2");
    assert.equal(await combination.inputValue(), "2,4");
    await dialog.getByRole("button", { name: "Mathematics · Completed", exact: true }).click();
    await year.selectOption("2028");
    assert.equal(await combination.inputValue(), "1,3,5,6");
    await year.selectOption("2027");
    await dialog.getByRole("button", { name: "Back", exact: true }).click();
    assert.equal(await math.getAttribute("aria-pressed"), "true");
    await next.click();
    assert.equal(await year.inputValue(), "2027");
    await dialog.getByRole("button", { name: "Physics · Completed", exact: true }).click();
    await dialog.getByRole("button", { name: "Review setup" }).click();
    assert.deepEqual(await phaseBounds(page), layout);
    assert.equal(await dialog.getByText(/Syllabus 2025–2027/).count(), 1);
    assert.equal(await dialog.getByText(/Syllabus 2026–2027/).count(), 1);
    assert.equal(await dialog.getByText(/Syllabus 2028–2030/).count(), 1);
    await screenshot(page, `${name}-3-review`);
    assert.deepEqual((await (await page.request.get(url + "/api/state")).json()).subjects, []);
    await page.close();
  }

  const science = await browser.newPage({ viewport: { width: 1440, height: 900 }, timezoneId: "Asia/Kolkata" });
  science.setDefaultTimeout(5000);
  await science.clock.install({ time: new Date("2027-12-31T23:58:00+05:30") });
  await science.goto(url);
  const wizard = science.getByRole("dialog");
  await continueSetup(wizard);
  for (const subject of ["Physics 9702", "Chemistry 9701", "Biology 9700"]) {
    await wizard.getByRole("button", { name: subject, exact: true }).click();
  }
  await wizard.getByRole("button", { name: "Continue" }).click();
  const practical = wizard.getByRole("checkbox", { name: /Paper 3/ });
  const scienceYear = wizard.getByLabel("Examination year");
  const scienceStage = wizard.getByLabel("Qualification or pathway");
  const nextScience = wizard.getByRole("button", { name: "Next subject" });
  await scienceYear.selectOption("2027");
  assert.equal(await practical.isChecked(), false);
  await practical.check();
  await nextScience.click();
  assert.deepEqual(await scienceYear.locator("option").allTextContents(),
    ["Choose year", "2027", "2028", "2029", "2030"]);
  await scienceYear.selectOption("2027");
  await scienceStage.selectOption("A");
  assert.equal(await practical.isChecked(), false);
  assert.equal(await wizard.getByText(/Paper 5 · Planning/).count(), 1);
  await screenshot(science, "science-2-configure");
  await nextScience.click();
  await scienceYear.selectOption("2028");
  assert.equal(await practical.isChecked(), false);
  await practical.check();
  await wizard.getByRole("button", { name: "Back", exact: true }).click();
  assert.equal(await scienceYear.inputValue(), "2027");
  assert.equal(await practical.isChecked(), false);
  await wizard.getByRole("button", { name: "Physics · Completed" }).click();
  assert.equal(await practical.isChecked(), true);
  await wizard.getByRole("button", { name: "Biology · Completed" }).click();
  assert.equal(await practical.isChecked(), true);
  await wizard.getByRole("button", { name: "Review setup" }).click();
  const review = name => wizard.locator(".setupReviewList > li").filter({ hasText: name });
  assert.match(await review("Physics").textContent(), /Paper 1 \+ Paper 2 \+ Paper 3/);
  assert.match(await review("Chemistry").textContent(), /Paper 1 \+ Paper 2 \+ Paper 4 \+ Paper 5/);
  assert.match(await review("Chemistry").textContent(), /Syllabus 2025–2027/);
  assert.match(await review("Biology").textContent(), /Paper 1 \+ Paper 2 \+ Paper 3/);
  await screenshot(science, "science-3-review");

  await science.clock.fastForward(3 * 60_000);
  await wizard.getByRole("alert").getByText(/examination years are no longer available/).waitFor();
  assert(await wizard.getByRole("button", { name: "Finish setup" }).isDisabled());
  await wizard.getByRole("button", { name: "Back", exact: true }).click();
  await wizard.getByRole("button", { name: "Chemistry · Pending" }).click();
  assert.deepEqual(await scienceYear.locator("option").allTextContents(),
    ["Choose year", "2028", "2029", "2030"]);
  assert.equal(await scienceYear.inputValue(), "");
  await science.clock.setFixedTime(new Date("2031-01-01T00:30:00+05:30"));
  await science.reload();
  await continueSetup(wizard);
  const exhausted = wizard.getByRole("button", { name: /Chemistry.*No bundled years from 2031/ });
  await exhausted.waitFor();
  assert(await exhausted.isDisabled());
  assert(await wizard.getByRole("button", { name: "Continue" }).isDisabled());
  await science.close();

  const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
  page.setDefaultTimeout(5000);
  await page.clock.setFixedTime(new Date(2027, 5, 1));
  await page.route("**/api/onboarding", route => route.fulfill({ status: 503, json: { detail: "Test catalogue unavailable" } }));
  await page.goto(url);
  const dialog = page.getByRole("dialog");
  await continueSetup(dialog);
  await dialog.getByRole("alert").getByText("Test catalogue unavailable").waitFor();
  await page.unroute("**/api/onboarding");
  await dialog.getByRole("button", { name: "Retry loading subjects" }).click();
  await dialog.getByRole("button", { name: "Skip setup" }).click();
  await dialog.waitFor({ state: "hidden" });
  await stopServer();
  url = await startServer();
  await page.goto(url);
  await page.getByRole("button", { name: "Start subject setup" }).waitFor();
  assert.equal(await dialog.count(), 0);
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await tab(page, "Subjects").click();
  for (const [section, singular] of [["Components & variants", "component"], ["Syllabus topics", "topic"]]) {
    await tab(page, section).click();
    const panel = page.getByRole("tabpanel", { name: section });
    await panel.getByText("No enabled subjects", { exact: true }).waitFor();
    assert.equal(await panel.getByRole("combobox", { name: "Subject", exact: true }).count(), 0);
    assert(await panel.getByRole("button", { name: `Add ${singular}` }).isDisabled());
  }
  await tab(page, "Subjects").click();
  const reopen = page.getByRole("button", { name: "Start subject setup" });
  await reopen.click();
  await page.keyboard.press("Escape");
  await dialog.waitFor({ state: "hidden" });
  assert(await reopen.evaluate(el => el === document.activeElement));
  await reopen.click();
  await continueSetup(dialog);
  const subjectsWithPracticals = { "9702": "Physics", "9701": "Chemistry", "9700": "Biology" };
  for (const [code, name] of Object.entries(subjectsWithPracticals)) {
    await dialog.getByRole("button", { name: `${name} ${code}`, exact: true }).click();
  }
  await dialog.getByRole("button", { name: "Continue" }).click();
  for (const year of ["2027", "2027"]) {
    await dialog.getByLabel("Examination year").selectOption(year);
    await dialog.getByRole("button", { name: "Next subject" }).click();
  }
  await dialog.getByLabel("Examination year").selectOption("2028");
  await dialog.getByRole("button", { name: "Review setup" }).click();

  let releaseRequest;
  const blocked = new Promise(resolve => { releaseRequest = resolve; });
  await page.route("**/api/onboarding/finish", async route => {
    await blocked;
    await route.fulfill({ status: 503, json: { detail: "Test import unavailable" } });
  });
  await dialog.getByRole("button", { name: "Finish setup" }).click();
  await dialog.getByRole("status").getByText("Setting up your workspace…").waitFor();
  assert(await dialog.getByRole("button", { name: "Finishing…" }).isDisabled());
  assert(await dialog.getByRole("button", { name: "Back" }).isDisabled());
  await page.keyboard.press("Escape");
  assert(await dialog.isVisible());
  releaseRequest();
  await dialog.getByRole("alert").getByText(/Test import unavailable/).waitFor();
  await page.unroute("**/api/onboarding/finish");
  await dialog.getByRole("button", { name: "Finish setup" }).click();
  await dialog.waitFor({ state: "hidden" });
  await page.getByRole("heading", { name: "Dashboard", exact: true }).waitFor();
  const state = async () => (await page.request.get(url + "/api/state")).json();
  const setup = await state();
  assert.equal(setup._onboarding.status, "completed");
  assert.deepEqual(new Set(setup.subjects.map(subject => subject.code)), new Set(Object.keys(subjectsWithPracticals)));
  assert.equal(setup.components.some(component => component.name === "3"), false);
  assert(setup.topics.length && setup.components.length);
  assert.deepEqual(setup.papers, []);
  assert.deepEqual(setup.attempts, []);

  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await tab(page, "Subjects").click();
  await page.locator(".listRow").filter({ hasText: "9701 · Chemistry" })
    .getByRole("button", { name: "Set up syllabus" }).click();
  await page.getByLabel("Examination year").selectOption("2027");
  await page.getByRole("link", { name: "Cambridge syllabus, version 2" }).waitFor();
  assert.match(await page.getByRole("link", { name: "Cambridge syllabus, version 2" }).getAttribute("href"), /664563-2025-2027/);

  await tab(page, "Components & variants").click();
  await page.getByText("Disabled Paper 3 presets are excluded from the Add Paper selector. Existing papers and attempts remain available.").waitFor();
  const componentsPanel = page.getByRole("tabpanel", { name: "Components & variants" });
  const componentSubject = componentsPanel.getByRole("combobox", { name: "Subject", exact: true });
  await componentSubject.waitFor();
  assert.deepEqual(await componentSubject.locator("option").evaluateAll(options => options.map(o => o.value)),
    setup.subjects.map(row => row.id));
  assert.equal(await componentSubject.inputValue(), setup.subjects[0].id);
  const practicalButton = (action, name) => page.getByRole("button", { name: `${action} ${name} Paper 3` });
  const practicalRow = label => page.locator(".listRow").filter({
    has: page.getByRole("button", { name: `Edit ${label}`, exact: true }),
  });
  const rowColor = row => row.locator(":scope > span").evaluate(el => getComputedStyle(el).color);

  for (const name of Object.values(subjectsWithPracticals)) {
    assert.equal(await componentSubject.inputValue(), setup.subjects[0].id);
    await practicalButton("Enable", name).click();
    await practicalButton("Disable", name).waitFor();
  }
  const enabledState = await state();
  for (const subject of enabledState.subjects) {
    await componentSubject.selectOption(subject.id);
    assert.deepEqual(await componentsPanel.getByRole("button", { name: /^Edit / })
      .evaluateAll(buttons => buttons.map(button => button.getAttribute("aria-label"))),
    enabledState.components.filter(row => row.subject === subject.id)
      .map(row => `Edit ${row.name}${row.variant} · ${row.stage}`));
    const enable = practicalButton("Enable", subject.name);
    const disable = practicalButton("Disable", subject.name);
    const variants = enabledState.components.filter(row => row.subject === subject.id && row.name === "3");
    assert(variants.some(row => row.variant === "3"));
    const practical = practicalRow("33 · AS");
    const written = practicalRow("12 · AS");
    const badge = practical.getByText("Disabled", { exact: true });
    const activeColor = await rowColor(practical);
    assert.equal(activeColor, await rowColor(written));
    assert.equal(await badge.count(), 0);

    await disable.click();
    await badge.waitFor();
    await enable.waitFor();
    assert.notEqual(await rowColor(practical), activeColor);
    assert.equal(await rowColor(written), activeColor);
    assert.equal(await written.getByText("Disabled", { exact: true }).count(), 0);
    for (const variant of variants) {
      await practicalRow(`3${variant.variant} · AS`)
        .getByText("Disabled", { exact: true }).waitFor();
    }

    await enable.click();
    await badge.waitFor({ state: "hidden" });
    await disable.waitFor();
    assert.equal(await rowColor(practical), activeColor);
    await disable.click();
    await badge.waitFor();
    await enable.waitFor();
  }
  assert.deepEqual((await state()).components, enabledState.components);

  await tab(page, "Syllabus topics").click();
  const topicsPanel = page.getByRole("tabpanel", { name: "Syllabus topics" });
  const topicSubject = topicsPanel.getByRole("combobox", { name: "Subject", exact: true });
  const subjectIds = setup.subjects.map(row => row.id);
  await topicSubject.waitFor();
  assert.deepEqual(await topicSubject.locator("option").evaluateAll(options => options.map(o => o.value)), subjectIds);
  assert.equal(await topicSubject.inputValue(), subjectIds[0]);
  const topicState = await state();
  for (const subject of topicState.subjects) {
    await topicSubject.selectOption(subject.id);
    const topics = topicState.topics.filter(row => row.subject === subject.id);
    assert.equal(await topicsPanel.getByRole("status").textContent(), `${topics.length} topics`);
    const orderedLabels = topics
      .map(row => topicState._syllabusTopicViews[row.id])
      .filter(views => views.some(view => !view.legacy))
      .map(views => views[0])
      .sort((a, b) => a.order - b.order || a.label.localeCompare(b.label, undefined, { numeric: true }))
      .map(view => view.context ? `${view.label} · ${view.context}` : view.label);
    assert.deepEqual(await topicsPanel.locator(".listRow > span").allTextContents(), orderedLabels);
  }
  // Use an empty custom subject to exercise both CRUD forms and fallback.
  await tab(page, "Subjects").click();
  await page.getByRole("button", { name: "Add subject", exact: true }).click();
  await dialog.getByLabel("Subject name").fill("Settings test");
  await dialog.getByLabel("Syllabus code").fill("TST");
  await dialog.getByRole("button", { name: "Save subject" }).click();
  await page.getByRole("button", { name: "Delete TST · Settings test" }).waitFor();
  const custom = (await state()).subjects.find(row => row.code === "TST");
  const removeSetting = async (scope, label) => {
    page.once("dialog", confirmation => confirmation.accept());
    const button = scope.getByRole("button", { name: `Delete ${label}`, exact: true });
    await button.click();
    await button.waitFor({ state: "detached" });
  };

  await tab(page, "Components & variants").click();
  await componentSubject.selectOption(custom.id);
  await componentsPanel.getByText("No components for this subject").waitFor();
  await practicalButton("Enable", "Physics").waitFor();
  await componentsPanel.getByRole("button", { name: "Add component" }).click();
  assert.equal(await dialog.getByRole("combobox", { name: "Subject", exact: true }).inputValue(), custom.id);
  await dialog.getByLabel("Component number").fill("1");
  await dialog.getByLabel("Variant").fill("1");
  await dialog.getByRole("button", { name: "Save component" }).click();
  await componentsPanel.getByRole("button", { name: "Edit 11 · AS" }).click();
  const originalComponent = (await state()).components.find(row => row.subject === custom.id);
  await dialog.getByLabel("Variant").fill("2");
  await dialog.getByRole("button", { name: "Save component" }).click();
  await componentsPanel.getByRole("button", { name: "Edit 12 · AS" }).waitFor();
  assert.equal((await state()).components.find(row => row.subject === custom.id).id, originalComponent.id);
  await removeSetting(componentsPanel, "12 · AS");
  await componentsPanel.getByText("No components for this subject").waitFor();

  await tab(page, "Syllabus topics").click();
  await topicSubject.selectOption(custom.id);
  await topicsPanel.getByText("No topics for this subject").waitFor();
  assert.equal(await topicsPanel.getByRole("status").textContent(), "0 topics");
  await topicsPanel.getByRole("button", { name: "Add topic" }).click();
  assert.equal(await dialog.getByRole("combobox", { name: "Subject", exact: true }).inputValue(), custom.id);
  await dialog.getByLabel("Topic name").fill("Custom topic");
  await dialog.getByLabel("Syllabus version").fill("2028");
  await dialog.getByRole("button", { name: "Save topic" }).click();
  await topicsPanel.getByRole("button", { name: "Edit Custom topic" }).click();
  const originalTopic = (await state()).topics.find(row => row.subject === custom.id);
  assert.equal(await topicsPanel.getByRole("status").textContent(), "1 topic");
  await dialog.getByLabel("Topic name").fill("Renamed topic");
  await dialog.getByRole("button", { name: "Save topic" }).click();
  await topicsPanel.getByRole("button", { name: "Edit Renamed topic" }).waitFor();
  assert.equal((await state()).topics.find(row => row.subject === custom.id).id, originalTopic.id);
  await removeSetting(topicsPanel, "Renamed topic");
  await topicsPanel.getByText("No topics for this subject").waitFor();

  await tab(page, "Subjects").click();
  await removeSetting(page.getByRole("tabpanel", { name: "Subjects" }), "TST · Settings test");
  await tab(page, "Components & variants").click();
  assert.equal(await componentSubject.inputValue(), subjectIds[0]);
  await tab(page, "Syllabus topics").click();
  assert.equal(await topicSubject.inputValue(), subjectIds[0]);

  await tab(page, "Workspace").click();
  const displayName = page.getByLabel("Display name");
  assert.equal(await displayName.getAttribute("placeholder"), "as-level-workspace");
  await displayName.fill("AS Level 2027");
  await tab(page, "Backup & data transfer").click();
  await page.getByRole("link", { name: "Full backup" }).waitFor();
  await tab(page, "Workspace").click();
  assert.equal(await displayName.inputValue(), "AS Level 2027");
  assert.equal((await state())._workspace.name, "as-level-workspace");
  await page.getByRole("button", { name: "Save name" }).click();
  await page.locator(".localIdentity strong").getByText("AS Level 2027").waitFor();
  assert.equal((await state())._workspace.directory, workspace);
  await screenshot(page, "sidebar-custom-workspace");

  await page.getByRole("button", { name: "Papers", exact: true }).click();
  await page.getByRole("button", { name: "Add paper", exact: true }).click();
  const component = dialog.getByLabel("Subject and component");
  assert.equal((await component.locator("option").allTextContents())
    .some(label => /(?:Physics|Chemistry|Biology) · 3[1-8]/.test(label)), false);
  await component.selectOption({ label: "Biology · 12 · AS" });
  await dialog.getByLabel("Exam year").fill("2025");
  await dialog.getByLabel("Session").selectOption("Oct/Nov");
  await dialog.getByRole("button", { name: "Save paper", exact: true }).click();
  await dialog.getByRole("button", { name: "New attempt" }).click();
  await page.getByLabel("Maximum marks").fill("40");
  await page.getByLabel("Total earned").fill("28");
  await page.getByRole("heading", { name: "70% · Grade N/A" }).waitFor();
  await page.getByRole("button", { name: "Complete attempt" }).click();
  await page.getByRole("cell", { name: "70% · N/A" }).waitFor();
  const before = await state();
  assert.equal(before.attempts[0].status, "Completed");
  await stopServer();
  url = await startServer();
  await page.goto(url + "/#papers");
  assert.deepEqual(await state(), before);
  assert.equal(await dialog.count(), 0);
  await page.getByRole("cell", { name: "70% · N/A" }).waitFor();
  const detailed = {
    ...before.attempts[0],
    mode: "Detailed",
    rows: [{ label: "1", earned: 28, maximum: 40, note: "Check $x^2$ again.",
      topic: before.topics.find(topic => topic.subject === before.subjects.find(s => s.code === "9700").id).id }],
    _previous: before.attempts[0],
  };
  const update = await page.request.put(url + "/api/records/attempts/" + detailed.id,
    { headers: { "X-Tracker": "local" }, data: detailed });
  assert(update.ok(), await update.text());
  for (const [day, earned] of [["2027-04-04", 24], ["2027-04-25", 32], ["2027-05-20", 35]]) {
    const id = randomUUID();
    const extra = await page.request.put(url + "/api/records/attempts/" + id, {
      headers: { "X-Tracker": "local" },
      data: { ...before.attempts[0], id, day, earned },
    });
    assert(extra.ok(), await extra.text());
  }

  for (const [size, viewport] of viewports) {
    await page.setViewportSize(viewport);
    for (const mode of ["Light", "Dark"]) {
      const theme = mode.toLowerCase();
      await page.goto(url + "/#settings");
      await waitForPage(page, "Settings");
      const appearance = page.getByRole("tabpanel", { name: "Appearance" });
      await appearance.getByRole("radio", { name: mode }).waitFor({ state: "attached" });
      await chooseAppearance(page, appearance, mode);
      assert.equal(await page.locator("html").evaluate(el => getComputedStyle(el).colorScheme), theme);
      assert(await noPageOverflow(page));
      if (size === "desktop") await screenshot(page, `settings-appearance-${theme}`);

      await tab(page, "Appearance").focus();
      await page.keyboard.press("End");
      assert.equal(await tab(page, "Backup & data transfer").getAttribute("aria-selected"), "true");
      await page.keyboard.press("ArrowLeft");
      assert.equal(await tab(page, "Workspace").getAttribute("aria-selected"), "true");
      await page.keyboard.press("Home");
      assert.equal(await tab(page, "Appearance").getAttribute("aria-selected"), "true");
      for (const name of ["Subjects", "Components & variants", "Syllabus topics", "Grade thresholds", "Exam countdowns"]) {
        await tab(page, name).click();
        await page.getByRole("tabpanel", { name }).waitFor();
        assert(await noPageOverflow(page));
        if (theme === "dark" && ["Subjects", "Components & variants", "Syllabus topics"].includes(name)) {
          await screenshot(page, `settings-${size}-${name.split(" ")[0].toLowerCase()}`);
        }
      }
      await page.goto(url);
      await waitForPage(page, "Dashboard");
      const axis = page.locator(".recharts-cartesian-axis-tick text").first();
      await axis.waitFor();
      const axisFill = await axis.evaluate(el => getComputedStyle(el).fill);
      assert.equal(axisFill, await page.locator(".trend .sub").first().evaluate(el => getComputedStyle(el).color));
      if (size === "desktop") {
        const chart = page.locator(".recharts-wrapper").first();
        const bounds = await chart.boundingBox();
        assert(bounds);
        await page.mouse.move(bounds.x + bounds.width / 2, bounds.y + bounds.height / 2);
        await chart.locator(".recharts-tooltip-wrapper[style*='visible']").waitFor();
        await page.mouse.move(10, 10);
      }
      assert(await noPageOverflow(page));
      assert.equal(await page.locator("html").getAttribute("data-appearance"), theme);
      if (size === "desktop") await screenshot(page, `dashboard-${theme}`);

      for (const [hash, title] of [["#papers", "Papers"], ["#topics", "Topics"], ["#analytics", "Analytics"], ["#error-log", "Error Log"]]) {
        await page.goto(url + "/" + hash);
        await waitForPage(page, title);
        await page.locator(".content .panel").first().waitFor();
        assert(await noPageOverflow(page));
      }
      const formula = page.getByRole("img", { name: "x^2", exact: true });
      await formula.waitFor();
      assert.equal(await formula.evaluate(svg => getComputedStyle(svg).fill), await formula.evaluate(svg => getComputedStyle(svg).color));
      await page.getByRole("button", { name: "Export", exact: true }).click();
      await dialog.waitFor();
      assert.equal(await dialog.evaluate(el => getComputedStyle(el).colorScheme), theme);
      if (size === "desktop") {
        const downloaded = page.waitForEvent("download");
        await dialog.getByRole("button", { name: "Download", exact: true }).click();
        const pdf = await downloaded;
        assert.match(pdf.suggestedFilename(), /\.pdf$/i);
        assert.equal(await pdf.failure(), null);
      }
      await page.keyboard.press("Escape");
      await page.goto(url + "/#mark-paper/" + detailed.id);
      await waitForPage(page, "Mark paper");
      await page.getByRole("heading", { name: "70% · Grade N/A" }).waitFor();
      assert(await noPageOverflow(page));
    }
  }

  await page.setViewportSize(viewports[0][1]);
  await page.goto(url + "/#settings");
  await chooseAppearance(page, page.getByRole("tabpanel", { name: "Appearance" }), "Light");
  await stopServer();
  url = await startServer(join(testRoot, "other-workspace"));
  await page.goto(url);
  await page.getByRole("heading", { name: "Make it yours" }).waitFor();
  assert.equal(await page.locator("html").getAttribute("data-appearance"), "light");
  assert.equal((await state())._workspace.name, "other-workspace");

  console.log("Four-phase onboarding, Settings, shared appearance, OS changes, workspace names, practical rows, backup and marking workflows passed.");

} finally {
  await browser?.close();
  await stopServer();
  await rm(testRoot, { recursive: true, force: true });
}
