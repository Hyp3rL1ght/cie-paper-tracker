import type { SetupCatalogue, SetupStage, SetupSubject } from "./repository";

export type SubjectDraft = {
  year?: number;
  stage: SetupStage;
  papers: Partial<Record<SetupStage, string>>;
  series?: string;
  includePractical?: boolean;
};

export const stageLabels: Record<SetupStage, string> = {
  AS: "AS Level",
  A: "A Level · all papers in one series",
  A2: "A Level · staged, A2 papers only",
};

export function eligibleYears(subject: SetupCatalogue[string], minimumYear: number) {
  return Object.keys(subject.years).map(Number).filter(year => year >= minimumYear).sort((a, b) => a - b);
}

export function papersFor(subject: SetupCatalogue[string], draft: SubjectDraft) {
  const routes = subject.years[draft.year ?? 0]?.routes[draft.stage] ?? [];
  return routes.length === 1 ? routes[0] :
    routes.find(route => route.join(",") === draft.papers[draft.stage]);
}

export function setupSelection(code: string, subject: SetupCatalogue[string], minimumYear: number, draft?: SubjectDraft): SetupSubject | undefined {
  if (!draft?.year || draft.year < minimumYear) return;
  const papers = papersFor(subject, draft);
  if (papers) return {
    code, year: draft.year, stage: draft.stage,
    papers: subject.optionalPractical && !draft.includePractical ? papers.filter(paper => paper !== 3) : papers,
    series: draft.series && subject.series.includes(draft.series) ? draft.series : null,
  };
}

export function carryForwardPapers(subject: SetupCatalogue[string], draft: SubjectDraft) {
  if (draft.stage !== "A2" || !draft.year) return;
  const { routes } = subject.years[draft.year];
  const papers = papersFor(subject, draft);
  if (!papers) return;
  // A staged route must complete a verified full A Level combination.
  return routes.AS.find(as => routes.A.some(full =>
    full.length === as.length + papers.length &&
    as.every(paper => !papers.includes(paper) && full.includes(paper)) &&
    papers.every(paper => full.includes(paper))
  ));
}
