"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useAuth } from "@clerk/nextjs";
import { TopBar } from "@/components/layout/top-bar";
import { MonthlyHeatmap } from "@/components/training/monthly-heatmap";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  ChevronLeft,
  ChevronRight,
  CheckCircle2,
  AlertTriangle,
  TrendingUp,
  Info,
  Mountain,
  Dumbbell,
  Calendar,
  Activity,
  Trophy,
} from "lucide-react";
import { getWeeklyReport } from "@/lib/api";
import type {
  WeeklyReport,
  WeeklyReportHighlight,
  WeeklyReportDay,
  WeeklyReportFreeSession,
} from "@/lib/types";

import { getPhaseName } from "@/lib/phase-labels";
import { boulderGradeSystemOf } from "@/lib/gradeUtils";
import { describeLimitSend } from "@/lib/limit-problems";
import { useUserState } from "@/lib/hooks/queries/use-user-state";
import { useMonthlyHeatmap } from "@/lib/hooks/queries/use-misc";
import { parseISODateLocal, shiftISODate, toISODateLocal } from "@/lib/dates";
import { progressionName, progressionTone, progressionValues, reportSessionName } from "@/lib/report-format";

// A286 — la barra Difficulty usa i token della scala assi/funzionali invece
// di cinque colori Tailwind grezzi; le classi sono affiancate a una legenda
// (DifficultyBar), perché su touch il `title` non esiste.
const DIFFICULTY_COLORS: Record<string, string> = {
  very_easy: "bg-success/60",
  easy: "bg-success",
  ok: "bg-warning",
  hard: "bg-axis-power-endurance",
  very_hard: "bg-danger",
};

const DIFFICULTY_LABELS: Record<string, string> = {
  very_easy: "Very Easy",
  easy: "Easy",
  ok: "OK",
  hard: "Hard",
  very_hard: "Very Hard",
};

// A286 — le pill della timeline erano testo bianco su verde/blu 500
// (2,28:1 e 3,68:1). Su fondo scuro il colore va usato come INCHIOSTRO su un
// fondo tenue dello stesso colore, mai come riempimento saturo.
const STATUS_COLORS: Record<string, string> = {
  done: "text-success bg-success/15 border-success/30",
  skipped: "text-muted-foreground bg-muted border-border",
  planned: "text-info bg-info/15 border-info/30",
};

const HIGHLIGHT_ICON: Record<string, typeof CheckCircle2> = {
  positive: CheckCircle2,
  progress: TrendingUp,
  warning: AlertTriangle,
  info: Info,
};

const HIGHLIGHT_STYLE: Record<string, string> = {
  positive: "text-success",
  progress: "text-info",
  warning: "text-warning",
  info: "text-muted-foreground",
};

const CATEGORY_LABELS: Record<string, string> = {
  finger_strength: "Finger Strength",
  boulder_power: "Boulder Power",
  endurance: "Endurance",
  complementaries: "Complementaries",
};

function shiftWeek(dateStr: string, delta: number): string {
  // A245 G-1 (F50): was `new Date(dateStr)` (UTC) + `toISOString()` (UTC) —
  // two timezone bugs that cancelled out only east of Greenwich.
  return shiftISODate(dateStr, delta * 7);
}

function formatDate(dateStr: string): string {
  const d = parseISODateLocal(dateStr);
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

export default function WeeklyReportPage() {
  return (
    <Suspense fallback={
      <div className="flex items-center justify-center py-12">
        <div className="h-8 w-8 animate-spin rounded-full border-2 border-primary border-t-transparent" />
      </div>
    }>
      <WeeklyReportContent />
    </Suspense>
  );
}

/** Return the Monday of the current ISO week as YYYY-MM-DD (local time).
 *
 * A286 — la chiave restava YYYY-MM-DD ma veniva formattata con `toISOString()`,
 * cioè in UTC: a Roma, fra mezzanotte e le 02:00, il lunedì locale diventava la
 * domenica UTC e la pagina apriva la settimana sbagliata. */
function currentMonday(): string {
  const d = new Date();
  const day = d.getDay(); // 0=Sun … 6=Sat
  const diff = d.getDate() - day + (day === 0 ? -6 : 1);
  const mon = new Date(d.getFullYear(), d.getMonth(), diff);
  return `${mon.getFullYear()}-${String(mon.getMonth() + 1).padStart(2, "0")}-${String(mon.getDate()).padStart(2, "0")}`;
}

function WeeklyReportContent() {
  const searchParams = useSearchParams();
  const { isLoaded: authReady } = useAuth();
  const paramStart = searchParams.get("week_start");
  const [weekStart, setWeekStart] = useState(paramStart || currentMonday());
  const [report, setReport] = useState<WeeklyReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  // A299: boulder display preference (the report carries Font).
  const gradeSystem = boulderGradeSystemOf(useUserState(authReady).data);
  // B398 (O7): the heatmap mounts only once the report has loaded, so its GET
  // started after the report's (a waterfall). Subscribing to the same query
  // here starts both together; <MonthlyHeatmap /> then opens on the cached
  // month. Same key as the card's own (local YYYY-MM of today).
  useMonthlyHeatmap(toISODateLocal(new Date()).slice(0, 7), authReady);

  // Sync state when searchParams change (e.g. Suspense hydration, SPA navigation)
  useEffect(() => {
    if (paramStart && paramStart !== weekStart) {
      setWeekStart(paramStart);
    }
  }, [paramStart]); // eslint-disable-line react-hooks/exhaustive-deps

  const fetchReport = useCallback(async (ws: string) => {
    if (!ws) return;
    setLoading(true);
    setError(null);
    try {
      const data = await getWeeklyReport(ws);
      setReport(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load report");
    } finally {
      setLoading(false);
    }
  }, []);

  // B155: gate on Clerk readiness
  useEffect(() => {
    if (!authReady) return;
    if (weekStart) fetchReport(weekStart);
  }, [weekStart, fetchReport, authReady]);

  const handlePrev = () => setWeekStart(shiftWeek(weekStart, -1));
  const handleNext = () => setWeekStart(shiftWeek(weekStart, 1));

  const reportDiscipline = (() => {
    const gt = (report?.context.goal as Record<string, unknown> | null)?.goal_type as string | undefined;
    if (gt === "boulder_grade") return "boulder" as const;
    if (gt === "all_round") return "all_round" as const;
    return "lead" as const;
  })();
  const phaseLabel = report?.context.phase_id
    ? getPhaseName(report.context.phase_id, reportDiscipline)
    : null;

  return (
    <>
      <TopBar title="Weekly Report" />

      <main className="mx-auto max-w-2xl space-y-4 p-4 pb-24">
        {/* Header + navigation */}
        <div className="flex items-center justify-between">
          <Button variant="ghost" size="sm" onClick={handlePrev}>
            <ChevronLeft className="size-4 mr-1" /> Prev
          </Button>
          <div className="flex items-center gap-2 flex-wrap justify-center">
            <span className="text-sm font-medium">
              {weekStart && formatDate(weekStart)} — {report ? formatDate(report.week_end) : ""}
            </span>
            {phaseLabel && <Badge variant="secondary">{phaseLabel}</Badge>}
            {report?.context.macrocycle_week && (
              <Badge variant="outline">
                Week {report.context.macrocycle_week}
                {report.context.macrocycle_total_weeks
                  ? ` / ${report.context.macrocycle_total_weeks}`
                  : ""}
              </Badge>
            )}
          </div>
          <Button variant="ghost" size="sm" onClick={handleNext}>
            Next <ChevronRight className="size-4 ml-1" />
          </Button>
        </div>

        {loading && (
          <div className="flex items-center justify-center py-12">
            <div className="h-8 w-8 animate-spin rounded-full border-2 border-primary border-t-transparent" />
          </div>
        )}

        {error && !loading && (
          <div className="rounded-lg border border-destructive/50 bg-destructive/10 p-4 text-center">
            <p className="text-sm text-destructive">{error}</p>
          </div>
        )}

        {!loading && !error && report && (
          <>
            {/* ── Weekly Summary (adherence + active days + load + time) ── */}
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-base">Weekly Summary</CardTitle>
              </CardHeader>
              <CardContent className="space-y-4">
                {/* Top row: adherence ring + stats */}
                <div className="flex items-center gap-6">
                  <AdherenceRing pct={report.adherence.pct} />
                  <div className="space-y-1 text-sm flex-1">
                    <p>{report.adherence.completed} / {report.adherence.planned} sessions completed</p>
                    {report.adherence.skipped > 0 && (
                      <p className="text-muted-foreground">{report.adherence.skipped} skipped</p>
                    )}
                    {report.adherence.added > 0 && (
                      <p className="text-muted-foreground">{report.adherence.added} added</p>
                    )}
                  </div>
                </div>

                {/* KPI grid */}
                <div className="grid grid-cols-3 gap-3">
                  {/* Active Days */}
                  <div className="text-center">
                    <p className="text-xs text-muted-foreground">Active Days</p>
                    <p className="text-lg font-bold">{report.active_days?.count ?? 0}<span className="text-xs font-normal text-muted-foreground">/7</span></p>
                    {report.active_days?.dots && (
                      <div className="flex justify-center gap-1 mt-1">
                        {report.active_days.dots.map((active, i) => (
                          <div
                            key={i}
                            className={`size-2 rounded-full ${active ? "bg-success" : "bg-muted/40"}`}
                          />
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Training Time */}
                  <div className="text-center">
                    <p className="text-xs text-muted-foreground">Time Trained</p>
                    <p className="text-lg font-bold">{report.training_time?.formatted ?? "—"}</p>
                    {report.training_time?.has_estimates && (
                      <p className="text-[10px] text-muted-foreground">incl. estimates</p>
                    )}
                  </div>

                  {/* Training Load — B422: rounded like the Load on Today and This Week
                      (same number, `load_done`; free sessions carry decimals). */}
                  <div className="text-center">
                    <p className="text-xs text-muted-foreground">Total Load</p>
                    <p className="text-lg font-bold">{Math.round(report.load.actual_total)}</p>
                    {report.load.outdoor_load > 0 && (
                      <p className="text-[10px] text-muted-foreground">+{Math.round(report.load.outdoor_load)} outdoor</p>
                    )}
                    {report.load.free_session_load > 0 && (
                      <p className="text-[10px] text-muted-foreground">+{Math.round(report.load.free_session_load)} free</p>
                    )}
                  </div>
                </div>

                {/* Load bar */}
                <LoadBar
                  planned={report.load.planned_total}
                  actual={report.load.actual_total}
                />
                <div className="flex gap-4 text-xs text-muted-foreground">
                  <span>{report.load.hard_days} hard day{report.load.hard_days !== 1 ? "s" : ""}</span>
                  <span>{report.load.recovery_days} rest day{report.load.recovery_days !== 1 ? "s" : ""}</span>
                </div>
              </CardContent>
            </Card>

            {/* ── Highlights ── */}
            {report.highlights.length > 0 && (
              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="text-base">Highlights</CardTitle>
                </CardHeader>
                <CardContent>
                  <ul className="space-y-2">
                    {report.highlights.map((h: WeeklyReportHighlight) => {
                      const Icon = HIGHLIGHT_ICON[h.type] ?? Info;
                      const style = HIGHLIGHT_STYLE[h.type] ?? "text-muted-foreground";
                      return (
                        <li key={h.key} className="flex items-start gap-2 text-sm">
                          <Icon className={`size-4 mt-0.5 shrink-0 ${style}`} />
                          <span>{h.text}</span>
                        </li>
                      );
                    })}
                  </ul>
                </CardContent>
              </Card>
            )}

            {/* ── Day-by-day timeline ── */}
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-base flex items-center gap-2">
                  <Calendar className="size-4" /> Day by Day
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="space-y-2">
                  {report.days.map((day: WeeklyReportDay) => (
                    <div
                      key={day.date}
                      className={`flex items-center gap-3 rounded-md px-3 py-2 text-sm ${
                        day.is_rest_day ? "opacity-50" : "bg-muted/30"
                      }`}
                    >
                      <span className="w-8 font-medium uppercase text-xs text-muted-foreground">
                        {day.weekday}
                      </span>
                      <span className="w-16 text-xs text-muted-foreground">
                        {formatDate(day.date)}
                      </span>
                      <div className="flex flex-wrap gap-1.5 flex-1">
                        {day.sessions.map((s, i) => (
                          <span
                            key={i}
                            className={`inline-block rounded-full border px-2 py-0.5 text-xs ${
                              STATUS_COLORS[s.status] ?? "text-muted-foreground bg-muted border-border"
                            }`}
                          >
                            {/* B421: the session's name, never the raw id */}
                            {reportSessionName(s)}
                          </span>
                        ))}
                        {day.outdoor && (
                          <span className="inline-flex items-center gap-1 rounded-full border border-success/30 bg-success/15 px-2 py-0.5 text-xs text-success">
                            <Mountain className="size-3" />
                            {day.outdoor.spot_name ?? "Outdoor"}
                            {day.outdoor.route_count != null && (
                              <span className="opacity-80">({day.outdoor.route_count})</span>
                            )}
                          </span>
                        )}
                        {day.other_activities?.map((oa, i) => (
                          <span key={oa.slot ?? `oa-${i}`} className="inline-flex items-center gap-1 rounded-full border border-axis-finger/30 bg-axis-finger/15 px-2 py-0.5 text-xs text-axis-finger">
                            <Activity className="size-3" />
                            {oa.name ?? "Other"}
                            {oa.feedback && (
                              <span className="opacity-80">· {oa.feedback}</span>
                            )}
                          </span>
                        ))}
                        {day.free_sessions?.map((fs: WeeklyReportFreeSession) => (
                          <span key={fs.id} className="inline-flex items-center gap-1 rounded-full border border-brand-secondary/30 bg-brand-secondary/15 px-2 py-0.5 text-xs text-brand-secondary">
                            {fs.context === "add_on" ? "+" : ""}Free: {fs.surface} {fs.preset_name}
                            <span className="opacity-80">
                              ({fs.total_climbs} {fs.climb_type}{fs.max_grade_sent ? `, max ${fs.max_grade_sent}` : ""}{fs.duration_minutes ? `, ${fs.duration_minutes}m` : ""})
                            </span>
                          </span>
                        ))}
                        {day.is_rest_day && (
                          <span className="text-xs text-muted-foreground italic">Rest</span>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>

            {/* ── Outdoor summary ── */}
            {report.outdoor.sessions > 0 && (
              <Card>
                <CardHeader className="pb-2">
                  <div className="flex items-center justify-between">
                    <CardTitle className="text-base flex items-center gap-2">
                      <Mountain className="size-4" /> Outdoor
                    </CardTitle>
                    <button
                      onClick={() => window.location.href = "/outdoor"}
                      className="text-xs text-primary hover:underline"
                    >
                      View all
                    </button>
                  </div>
                </CardHeader>
                <CardContent>
                  <div className="grid grid-cols-2 gap-3 text-sm">
                    <div>
                      <p className="text-muted-foreground text-xs">Sessions</p>
                      <p className="font-medium">{report.outdoor.sessions}</p>
                    </div>
                    <div>
                      <p className="text-muted-foreground text-xs">Routes</p>
                      <p className="font-medium">
                        {report.outdoor.routes_sent}/{report.outdoor.routes_attempted} sent
                      </p>
                      {/* A324: sends are on lead only; a route climbed clean on
                          second / top-rope is not a failed one. */}
                      {(report.outdoor.routes_clean_non_lead ?? 0) > 0 && (
                        <p className="text-xs text-info">
                          {report.outdoor.routes_clean_non_lead} clean on 2nd/TR
                        </p>
                      )}
                    </div>
                    <div>
                      <p className="text-muted-foreground text-xs">Send Rate</p>
                      <p className="font-medium">{report.outdoor.send_pct}%</p>
                    </div>
                    {report.outdoor.top_grade_attempted && (
                      <div>
                        <p className="text-muted-foreground text-xs">Top Attempt</p>
                        <p className="font-medium">{report.outdoor.top_grade_attempted}</p>
                      </div>
                    )}
                    {report.outdoor.top_grade_sent && (
                      <div>
                        <p className="text-muted-foreground text-xs">Top Send</p>
                        <p className="font-medium">{report.outdoor.top_grade_sent}</p>
                      </div>
                    )}
                    {report.outdoor.onsight_pct > 0 && (
                      <div>
                        <p className="text-muted-foreground text-xs">Onsight Rate</p>
                        <p className="font-medium">{report.outdoor.onsight_pct}%</p>
                      </div>
                    )}
                    {report.outdoor.spots.length > 0 && (
                      <div className="col-span-2">
                        <p className="text-muted-foreground text-xs">Spots</p>
                        <p className="font-medium">{report.outdoor.spots.join(", ")}</p>
                      </div>
                    )}
                  </div>
                </CardContent>
              </Card>
            )}

            {/* ── A299 (R6c §7): hardest boulder sent per surface ── */}
            {report.limit_sends && report.limit_sends.length > 0 && (
              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="text-base flex items-center gap-2">
                    <Trophy className="size-4" /> Hardest sends
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <ul className="space-y-2 text-sm">
                    {report.limit_sends.map((row) => {
                      const d = describeLimitSend(row, gradeSystem);
                      return (
                        <li key={row.surface} className="flex items-baseline justify-between gap-3">
                          <div className="min-w-0">
                            <p className="font-medium">{d.surface}</p>
                            <p className="text-xs text-muted-foreground">{d.detail}</p>
                          </div>
                          <span className="shrink-0 text-base font-semibold tabular-nums">{d.grade}</span>
                        </li>
                      );
                    })}
                  </ul>
                </CardContent>
              </Card>
            )}

            {/* ── Stimulus balance grid ── */}
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-base flex items-center gap-2">
                  <Dumbbell className="size-4" /> Stimulus Balance
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="grid grid-cols-2 gap-3">
                  {Object.entries(report.stimulus_balance).map(([cat, data]) => (
                    <div key={cat} className="rounded-md bg-muted/30 p-3">
                      <p className="text-xs font-medium mb-1">
                        {CATEGORY_LABELS[cat] ?? cat.replace(/_/g, " ")}
                      </p>
                      <p className="text-lg font-bold">
                        {data.sessions_this_week}
                        <span className="text-xs font-normal text-muted-foreground ml-1">
                          session{data.sessions_this_week !== 1 ? "s" : ""}
                        </span>
                      </p>
                      {data.days_since_last != null && (
                        <p className={`text-xs ${data.days_since_last > 10 ? "text-warning" : "text-muted-foreground"}`}>
                          {data.days_since_last}d since last
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>

            {/* ── Progression table ── */}
            {report.progression.length > 0 && (
              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="text-base flex items-center gap-2">
                    <TrendingUp className="size-4" /> Progression
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <div className="space-y-2">
                    {report.progression.map((p, i) => {
                      // B421: catalog name + unit; a decrease is muted, not red
                      // (a deload lowers loads on purpose).
                      const v = progressionValues(p, gradeSystem);
                      const tone = progressionTone(p.direction);
                      return (
                        <div key={i} className="flex flex-wrap items-center gap-x-3 gap-y-0.5 text-sm">
                          <span className="min-w-0 font-medium">{progressionName(p)}</span>
                          <div className="ml-auto flex shrink-0 items-center gap-2">
                            <span className="text-muted-foreground">{v.previous}</span>
                            <span className="text-muted-foreground">&rarr;</span>
                            <span className={tone.value}>
                              {v.current}
                              {v.unit && <span className="ml-1 text-xs font-normal text-muted-foreground">{v.unit}</span>}
                            </span>
                            {p.change_pct != null && (
                              <Badge variant="outline" className={`text-xs ${tone.badge}`}>
                                {p.change_pct > 0 ? "+" : ""}{p.change_pct}%
                              </Badge>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </CardContent>
              </Card>
            )}

            {/* ── Difficulty distribution ── */}
            {Object.keys(report.difficulty.distribution).length > 0 && (
              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="text-base">Difficulty</CardTitle>
                </CardHeader>
                <CardContent className="space-y-2">
                  <DifficultyBar distribution={report.difficulty.distribution} />
                  {report.difficulty.avg_label && (
                    <p className="text-xs text-muted-foreground">
                      Average: {DIFFICULTY_LABELS[report.difficulty.avg_label] ?? report.difficulty.avg_label}
                    </p>
                  )}
                  {(report.difficulty.unrated_count ?? 0) > 0 && (
                    <p className="text-xs text-muted-foreground">
                      {report.difficulty.unrated_count} session{report.difficulty.unrated_count === 1 ? "" : "s"} not rated
                    </p>
                  )}
                </CardContent>
              </Card>
            )}

            {/* Back to week */}
            <div className="flex justify-center pt-2">
              <a href="/week">
                <Button variant="outline" size="sm">
                  <ChevronLeft className="size-4 mr-1" /> Back to Week
                </Button>
              </a>
            </div>
          </>
        )}

        {!loading && !error && !report && (
          <div className="rounded-lg border border-dashed p-8 text-center">
            <p className="text-muted-foreground">No report data available.</p>
          </div>
        )}

        {/* A236: monthly rest-positive heatmap — always available */}
        {!loading && <MonthlyHeatmap />}
      </main>
    </>
  );
}

/* ────────────────────────────────────────────────────────────────────── */
/* Sub-components                                                        */
/* ────────────────────────────────────────────────────────────────────── */

function AdherenceRing({ pct }: { pct: number }) {
  const size = 72;
  const stroke = 6;
  const r = (size - stroke) / 2;
  const circ = 2 * Math.PI * r;
  const dash = (pct / 100) * circ;

  return (
    <div className="relative" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90">
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke="currentColor"
          strokeWidth={stroke}
          className="text-muted/30"
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke="currentColor"
          strokeWidth={stroke}
          strokeDasharray={`${dash} ${circ}`}
          strokeLinecap="round"
          className={pct >= 80 ? "text-success" : pct >= 50 ? "text-warning" : "text-danger"}
        />
      </svg>
      <span className="absolute inset-0 flex items-center justify-center text-sm font-bold">
        {Math.round(pct)}%
      </span>
    </div>
  );
}

function LoadBar({ planned, actual }: { planned: number; actual: number }) {
  const max = Math.max(planned, actual, 1);
  const plannedPct = (planned / max) * 100;
  const actualPct = (actual / max) * 100;

  return (
    <div className="space-y-1.5">
      <div className="flex items-center gap-2 text-xs">
        <span className="w-16 text-muted-foreground">Planned</span>
        <div className="flex-1 h-3 rounded-full bg-muted/30 overflow-hidden">
          <div className="h-full rounded-full bg-info/60" style={{ width: `${plannedPct}%` }} />
        </div>
        <span className="w-10 text-right font-medium">{planned}</span>
      </div>
      <div className="flex items-center gap-2 text-xs">
        <span className="w-16 text-muted-foreground">Actual</span>
        <div className="flex-1 h-3 rounded-full bg-muted/30 overflow-hidden">
          <div
            className={`h-full rounded-full ${
              actual > planned * 1.2
                ? "bg-warning"
                : actual >= planned * 0.8
                ? "bg-success"
                : "bg-danger/70"
            }`}
            style={{ width: `${actualPct}%` }}
          />
        </div>
        <span className="w-10 text-right font-medium">{actual}</span>
      </div>
    </div>
  );
}

function DifficultyBar({ distribution }: { distribution: Record<string, number> }) {
  const order = ["very_easy", "easy", "ok", "hard", "very_hard"];
  const total = Object.values(distribution).reduce((a, b) => a + b, 0);
  if (total === 0) return null;
  const present = order.filter((l) => (distribution[l] ?? 0) > 0);

  // A286 — cinque bande colorate senza legenda: su touch il `title` non esiste,
  // quindi la barra non era leggibile. La legenda sotto è la vera etichetta.
  return (
    <div className="space-y-2">
      <div className="flex h-4 overflow-hidden rounded-full">
        {present.map((label) => {
          const count = distribution[label] ?? 0;
          const pct = (count / total) * 100;
          return (
            <div
              key={label}
              className={DIFFICULTY_COLORS[label]}
              style={{ width: `${pct}%` }}
              title={`${DIFFICULTY_LABELS[label]}: ${count}`}
            />
          );
        })}
      </div>
      <ul className="flex flex-wrap gap-x-3 gap-y-1">
        {present.map((label) => (
          <li key={label} className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <span className={`size-2.5 shrink-0 rounded-xs ${DIFFICULTY_COLORS[label]}`} />
            <span>{DIFFICULTY_LABELS[label]}</span>
            <span className="font-mono text-foreground">{distribution[label]}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
