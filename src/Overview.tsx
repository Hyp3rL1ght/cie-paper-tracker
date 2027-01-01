import { useState } from "react";
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
  Line,
  ComposedChart,
} from "recharts";
import {
  FileCheck2,
  Target,
  GraduationCap,
  TrendingUp,
  CalendarDays,
  History,
  ArrowUpRight,
  Plus,
  SlidersHorizontal,
} from "lucide-react";
import {
  type DB,
  type Attempt,
  type Save,
  localDay,
  info,
  result,
  percent,
  summary,
  dateText,
  priorities,
  questions,
  topicLabel,
} from "./data";
import { Select, pairs, Empty, Field } from "./ui";
export function Heat({ items }: { items: Attempt[] }) {
  const counts = new Map<string, number>();
  items.forEach((a) => counts.set(a.day, (counts.get(a.day) || 0) + 1));
  const cells = Array.from({ length: 112 }, (_, i) => {
    const d = new Date();
    d.setDate(d.getDate() - 111 + i);
    const day = localDay(d),
      n = counts.get(day) || 0;
    return (
      <i
        key={day}
        title={day + " · " + n + " completed"}
        data-level={Math.min(3, n)}
      />
    );
  });
  return (
    <section className="panel">
      <h2>
        <CalendarDays />
        Study activity
      </h2>
      <p className="sub">Completed attempts over the last 16 weeks</p>
      <div className="heat">{cells}</div>
      <div className="heatFoot">
        Less <i />
        <i />
        <i />
        <i /> More
      </div>
    </section>
  );
}
function Trend({
  items,
  d,
  rolling,
}: {
  items: Attempt[];
  d: DB;
  rolling: boolean;
}) {
  const points = items.map((a, i) => ({
    day: dateText(a.day),
    score: result(a, d).pct,
    average:
      items
        .slice(Math.max(0, i - 4), i + 1)
        .reduce((n, a) => n + result(a, d).pct!, 0) / Math.min(i + 1, 5),
  }));
  const Chart = rolling ? ComposedChart : AreaChart;
  return (
    <section className="panel trend">
      <div className="split">
        <h2>
          <TrendingUp />
          Performance trend
        </h2>
        <small className="legend">
          <i />
          Score {rolling && " / rolling mean"}
        </small>
      </div>
      <p className="sub">
        {rolling
          ? "Trailing mean of the latest five attempts"
          : "Score by completion date"}
      </p>
      <div className="plot">
        {points.length ? (
          <ResponsiveContainer width="100%" height="100%">
            <Chart
              data={points}
              margin={{ top: 12, right: 16, left: -16, bottom: 0 }}
            >
              <defs>
                <linearGradient id="area" x2="0" y2="1">
                  <stop stopColor="var(--chart-area)" stopOpacity=".35" />
                  <stop offset="1" stopColor="var(--chart-area)" stopOpacity=".01" />
                </linearGradient>
              </defs>
              <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
              <XAxis dataKey="day" tick={{ fill: "var(--muted)", fontSize: 11 }} axisLine={{ stroke: "var(--chart-axis)" }} tickLine={{ stroke: "var(--chart-axis)" }} />
              <YAxis
                domain={[0, 100]}
                tickFormatter={(v) => v + "%"}
                tick={{ fill: "var(--muted)", fontSize: 11 }} axisLine={{ stroke: "var(--chart-axis)" }} tickLine={{ stroke: "var(--chart-axis)" }}
              />
              <Tooltip
                contentStyle={{
                  background: "var(--control)",
                  border: "1px solid var(--chart-axis)",
                  color: "var(--text)",
                }}
                formatter={(v) => percent(Number(v))}
              />
              <Area
                dataKey="score"
                type="linear"
                fill="url(#area)"
                stroke="var(--chart-score)"
                dot={{ r: 3 }}
                isAnimationActive={false}
              />
              {rolling && (
                <Line
                  isAnimationActive={false}
                  dataKey="average"
                  stroke="var(--chart-average)"
                  dot={false}
                />
              )}
            </Chart>
          </ResponsiveContainer>
        ) : (
          <div className="emptyPlot">
            {[100, 75, 50, 25, 0].map((v) => (
              <div key={v}>
                <small>{v}%</small>
                <i />
              </div>
            ))}
            <span>
              <TrendingUp size={20} />
              <b>Your trend starts here</b>
              <small>Complete a paper to see your scores over time.</small>
            </span>
          </div>
        )}
      </div>
    </section>
  );
}
export function Overview({
  d,
  page,
  go,
  edit,
  save,
}: {
  d: DB;
  page: string;
  go?: (s: string) => void;
  edit: (a: Attempt) => void;
  save: Save;
}) {
  const [subject, S] = useState(""),
    [component, C] = useState(""),
    [start, F] = useState(""),
    [end, E] = useState(""),
    [range, R] = useState(""),
    [kind, K] = useState("Full paper");
  const dashboard = page === "Dashboard",
    topics = page === "Topics";
  const floor = new Date();
  floor.setDate(floor.getDate() - Number(range) + 1);
  const items = d.attempts
    .filter((a) => {
      const p = d.papers.find((p) => p.id === a.paper)!,
        { s } = info(d, p);
      return (
        a.status === "Completed" &&
        (!subject || s.id === subject) &&
        (!component || p.component === component) &&
        (!kind || a.kind === kind) &&
        (!range || a.day >= localDay(floor)) &&
        (!start || a.day >= start) &&
        (!end || a.day <= end)
      );
    })
    .sort((a, b) => a.day.localeCompare(b.day));
  const subjectCodes = new Map(d.subjects.map(item => [item.id, item.code]));
  const paperYears = new Map(d.papers.map(paper => [paper.id, paper.year]));
  const m = summary(items, d),
    pr = priorities(items, d),
    rows = questions(items),
    possible = items.reduce((n, a) => n + (result(a, d).maximum || 0), 0),
    tagged = pr.reduce((n, r) => n + r.max, 0);
  const displayedTopics = topics ? [...pr].sort((a, b) =>
    (subjectCodes.get(a.topic.subject) ?? "").localeCompare(subjectCodes.get(b.topic.subject) ?? "") ||
    a.order - b.order || a.label.localeCompare(b.label, undefined, { numeric: true }),
  ) : pr;
  const exam = d.exams
    .filter((e) => e.day >= localDay() && (!subject || subject === e.subject))
    .sort((a, b) => a.day.localeCompare(b.day))[0];
  const attemptRow = (a: Attempt) => {
    const p = d.papers.find((p) => p.id === a.paper)!,
      { s, code } = info(d, p),
      r = result(a, d);
    return (
      <button className="listRow" key={a.id} onClick={() => edit(a)}>
        <span>
          <b>
            {code} · {s.name}
          </b>
          <small>
            {dateText(a.day)} · {a.kind}
          </small>
        </span>
        <strong>
          {percent(r.pct)} · {r.grade ?? "N/A"}
        </strong>
      </button>
    );
  };
  return (
    <>
      <div className="filters">
        <SlidersHorizontal size={15} />
        <Select
          label="Subject"
          value={subject}
          onChange={(v) => {
            S(v);
            C("");
          }}
          all="All subjects"
          items={d.subjects.map((s) => [s.id, s.name])}
        />
        {!dashboard && (
          <Select
            label="Component"
            all="All components"
            value={component}
            onChange={C}
            items={d.components
              .filter((c) => !subject || c.subject === subject)
              .map((c) => [
                c.id,
                (d.subjects.find((s) => s.id === c.subject)?.code ?? "") +
                  "/" +
                  c.name +
                  c.variant,
              ])}
          />
        )}
        <Select
          label="Date range"
          value={range}
          onChange={R}
          all="All time"
          items={[
            ["30", "Last 30 days"],
            ["90", "Last 90 days"],
          ]}
        />
        {dashboard && go && (
          <button
            className="primary markAction"
            onClick={() => go("Mark paper")}
          >
            <Plus size={16} />
            Mark a paper
          </button>
        )}
        {!dashboard && (
          <>
            <Field label="From">
              <input
                type="date"
                value={start}
                onChange={(e) => F(e.target.value)}
              />
            </Field>
            <Field label="Until">
              <input
                type="date"
                value={end}
                min={start}
                onChange={(e) => E(e.target.value)}
              />
            </Field>
            <Select
              label="Attempt type"
              all="All attempt types"
              value={kind}
              onChange={K}
              items={pairs(["Full paper", "Topical practice"])}
            />
          </>
        )}
      </div>
      {dashboard && (
        <div className="metrics">
          {[
            [FileCheck2, "Completed papers", m.count, "Full-paper attempts"],
            [
              Target,
              "Average score",
              percent(m.pct),
              "Mean of attempt percentages",
            ],
            [
              GraduationCap,
              "Average grade",
              m.grade,
              m.known + " known component grades",
            ],
          ].map((v, i) => {
            const [Icon, label, value, desc] = v as [
              typeof Target,
              string,
              string,
              string,
            ];
            return (
              <section key={label} className={"metric tone" + i}>
                <div>
                  <span className="metricIcon">
                    <Icon size={19} />
                  </span>
                  <b>{label}</b>
                </div>
                <strong>{value}</strong>
                <small>{desc}</small>
                <svg viewBox="0 0 120 50" aria-hidden="true">
                  <path
                    d={
                      [
                        "M0 54Q24 47 40 33T75 28T120 9",
                        "M0 54Q27 48 44 32T78 26T120 7",
                        "M0 54Q25 45 46 32T82 25T120 10",
                      ][i]
                    }
                    fill="none"
                    stroke="currentColor"
                  />
                </svg>
              </section>
            );
          })}
        </div>
      )}
      {!topics && <Trend d={d} items={items} rolling={!dashboard} />}
      {!topics && (
        <div className="two">
          <section className="panel">
            <div className="split">
              <h2>
                <History />
                Recent attempts
              </h2>
              {go && (
                <button className="link" onClick={() => go("Papers")}>
                  Library <ArrowUpRight size={14} />
                </button>
              )}
            </div>
            {items.length ? (
              items.slice(-4).reverse().map(attemptRow)
            ) : (
              <Empty title="No completed attempts yet">
                Your marked papers will appear here.
              </Empty>
            )}
          </section>
          <Heat items={items} />
        </div>
      )}
      {dashboard && exam && (
        <section className="panel">
          <h2>
            <CalendarDays />
            {exam.name}
          </h2>
          <p>
            {dateText(exam.day)} ·{" "}
            {Math.round(
              (Date.parse(exam.day) - Date.parse(localDay())) / 86400000,
            )}{" "}
            days to go
          </p>
        </section>
      )}
      {!dashboard && (
        <>
          <p className="sub">Completed attempts · Retakes included</p>
          <section className="panel">
            <h2>{topics ? "Topic performance" : "Revision priorities"}</h2>
            <p className="sub">
              {tagged} of {possible} possible marks tagged ·{" "}
              {percent(possible ? (100 * tagged) / possible : null)} coverage
            </p>
            {pr.length ? (
              <div className="scroll">
                <table>
                  <thead>
                    <tr>
                      {[
                        "Topic",
                        ...(!subject ? ["Subject"] : []),
                        "Questions",
                        "Accuracy",
                        "Marks lost",
                      ].map((x) => (
                        <th key={x}>{x}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {displayedTopics.map((x) => (
                      <tr key={x.key}>
                        <td>
                          {x.label}
                          {x.historical && <small className="sub"> · Historical component tag</small>}
                        </td>
                        {!subject && <td>{subjectCodes.get(x.topic.subject)}</td>}
                        <td>{x.count}</td>
                        <td>{percent(x.accuracy)}</td>
                        <td>{x.lost}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <Empty title="No tagged questions">
                Assign topics while marking individual questions.
              </Empty>
            )}
          </section>
          {topics ? (
            <section className="panel">
              <h2>Question history</h2>
              {rows
                .filter((x) => x.r.topic)
                .reverse()
                .map(({ a, r, index }) => {
                  const topic = d.topics.find(t => t.id === r.topic);
                  return (
                    <button
                      className="listRow"
                      key={a.id + index}
                      onClick={() => edit(a)}
                    >
                      <span>
                        {dateText(a.day)} · Q{r.label} ·{" "}
                        {topic && topicLabel(d, topic, !subject, paperYears.get(a.paper))}
                      </span>
                      {r.earned} / {r.maximum}
                    </button>
                  );
                })}
              {!tagged && <Empty title="No topic history yet" />}
            </section>
          ) : (
            <>
              <div className="two">
                <section className="panel">
                  <h2>Component grade distribution</h2>
                  {[..."ABCDEU", "N/A"].map((g) => {
                    const n = items.filter(
                      (a) => (result(a, d).grade ?? "N/A") === g,
                    ).length;
                    return (
                      <div className="barRow" key={g}>
                        {g}
                        <progress value={n} max={items.length || 1} />
                        {n}
                      </div>
                    );
                  })}
                </section>
                <section className="panel">
                  <h2>Component breakdown</h2>
                  {d.components.map((c) => {
                    const a = items.filter(
                      (a) =>
                        d.papers.find((p) => p.id === a.paper)?.component ===
                        c.id,
                    );
                    return a.length ? (
                      <p key={c.id}>
                        {
                          info(
                            d,
                            d.papers.find((p) => p.id === a[0].paper)!,
                          ).code
                        }{" "}
                        · {a.length} attempts ·{" "}
                        {percent(
                          a.reduce((n, a) => n + result(a, d).pct!, 0) /
                            a.length,
                        )}
                      </p>
                    ) : null;
                  })}
                  {!items.length && <Empty title="No component results yet" />}
                </section>
              </div>
              <section className="panel">
                <h2>Retake comparison</h2>
                {d.papers
                  .filter(
                    (p) =>
                      items.filter(
                        (a) => a.paper === p.id && a.kind === "Full paper",
                      ).length > 1,
                  )
                  .map((p) => (
                    <div key={p.id}>
                      <h3>{info(d, p).title}</h3>
                      {items
                        .filter(
                          (a) => a.paper === p.id && a.kind === "Full paper",
                        )
                        .map(attemptRow)}
                    </div>
                  ))}
                {!d.papers.some(
                  (p) =>
                    items.filter(
                      (a) => a.paper === p.id && a.kind === "Full paper",
                    ).length > 1,
                ) && <Empty title="No retakes to compare" />}
              </section>
              <section className="panel">
                <h2>Mistake journal</h2>
                {rows
                  .filter((x) => x.r.category || x.r.note)
                  .map(({ a, r, index }) => (
                    <label className="listRow" key={a.id + index}>
                      <span>
                        <b>
                          {r.category || "Mistake note"} · Q{r.label}
                        </b>
                        <small>
                          {dateText(a.day)} · {r.note}
                        </small>
                      </span>
                      <span>
                        Resolved{" "}
                        <input
                          type="checkbox"
                          checked={r.resolved}
                          onChange={(e) =>
                            void save(
                              "attempts",
                              {
                                ...a,
                                rows: a.rows.map((v, i) =>
                                  i === index
                                    ? { ...v, resolved: e.target.checked }
                                    : v,
                                ),
                              },
                              a,
                            ).catch(() => {})
                          }
                        />
                      </span>
                    </label>
                  ))}
                {!rows.some((x) => x.r.category || x.r.note) && (
                  <Empty title="No mistakes recorded" />
                )}
              </section>
            </>
          )}
        </>
      )}
    </>
  );
}
