import {
  AlarmClock,
  BadgePercent,
  Calculator,
  CheckCircle2,
  ChevronDown,
  CircleDollarSign,
  Coffee,
  Gauge,
  Landmark,
  ListChecks,
  PiggyBank,
  Receipt,
  Repeat,
  RotateCcw,
  Target,
  ThumbsUp,
  TrendingUp,
  Upload,
  UtensilsCrossed,
  X,
  Zap,
} from "lucide-react";
import { useState } from "react";
import { useFindingState, useSavings, useTransactions } from "@/api/hooks";
import type { Finding, SavingsOverview, Subscription } from "@/api/types";
import { EmptyState, PageBody, PageHeader } from "@/components/Layout";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  ColorDot,
  LinkButton,
  Skeleton,
  Slider,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
  Tooltip,
} from "@/components/ui/primitives";
import { useDrilldown } from "@/lib/drilldown";
import { cn, eur, formatDate, formatMonth, percent, pluralize } from "@/lib/utils";

const RULE_META: Record<string, { label: string; icon: typeof Repeat; color: string }> = {
  subscriptions: { label: "Subscription", icon: Repeat, color: "#ec4899" },
  budget_overrun: { label: "Over budget", icon: Gauge, color: "#f97316" },
  spending_creep: { label: "Spending creep", icon: TrendingUp, color: "#eab308" },
  frequent_small_purchases: { label: "Small purchases", icon: Coffee, color: "#a16207" },
  fees_and_interest: { label: "Fees & interest", icon: Receipt, color: "#dc2626" },
  eating_out_share: { label: "Eating out", icon: UtensilsCrossed, color: "#f97316" },
  rising_fixed_bills: { label: "Rising bill", icon: Zap, color: "#0ea5e9" },
};

export default function SavingsPage() {
  const { data, isLoading } = useSavings();
  return (
    <>
      <PageHeader
        title="Savings potential"
        description="Explicit, testable rules, each with an estimated amount and the transactions behind it."
      />
      <PageBody>
        {isLoading || !data ? (
          <div className="grid gap-5">
            <Skeleton className="h-40 rounded-2xl" />
            <Skeleton className="h-96 rounded-2xl" />
          </div>
        ) : data.empty ? (
          <EmptyState
            icon={PiggyBank}
            title="No data to analyze yet"
            description="Import a few months of bank exports. Savings rules need history to spot subscriptions, creeping costs and frequent small purchases."
            action={
              <LinkButton to="/import">
                <Upload /> Import CSV
              </LinkButton>
            }
          />
        ) : (
          <div className="grid gap-5">
            <Headline data={data} />
            <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_380px]">
              <FindingsPanel data={data} />
              <div className="grid content-start gap-5">
                <WhatIf data={data} />
              </div>
            </div>
            <Subscriptions subs={data.subscriptions ?? []} />
          </div>
        )}
      </PageBody>
    </>
  );
}

function Headline({ data }: { data: SavingsOverview }) {
  const h = data.headline!;
  const rate = h.savings_rate ?? 0;
  const projected = h.projected_rate ?? rate;
  const target = h.target_rate;
  const max = Math.max(target, projected, rate, 0.05) * 1.25;
  const window = data.window;
  return (
    <Card className="overflow-hidden">
      <div className="grid gap-0 md:grid-cols-[1.2fr_1fr]">
        <div className="relative overflow-hidden bg-gradient-to-br from-indigo-600 via-violet-600 to-fuchsia-600 p-6 text-white">
          <div className="pointer-events-none absolute -right-16 -bottom-24 size-72 rounded-full bg-white/10 blur-2xl" />
          <div className="flex items-center gap-2 text-sm text-white/80">
            <PiggyBank className="size-4" /> Total potential
          </div>
          <div className="mt-2 flex flex-wrap items-baseline gap-x-4 gap-y-1">
            <span
              className="tabular text-4xl font-semibold tracking-tight"
              data-testid="potential-month"
            >
              {eur(h.potential_monthly_cents)}
            </span>
            <span className="text-white/80">per month</span>
          </div>
          <div className="tabular mt-1 text-lg text-white/90">
            {eur(h.potential_yearly_cents)} per year
          </div>
          <p className="mt-4 max-w-md text-sm text-white/75">
            Based on {window?.months.length ?? 0} months
            {window?.from && window.to
              ? ` (${formatMonth(window.from, true)} – ${formatMonth(window.to, true)})`
              : ""}
            . Each transaction counts toward at most one finding.
          </p>
        </div>
        <div className="grid gap-4 p-6">
          <div className="grid grid-cols-3 gap-3 text-sm">
            <Metric label="Income / mo" value={eur(h.income_monthly_cents, { compact: true })} />
            <Metric
              label="Spending / mo"
              value={eur(h.spending_monthly_cents, { compact: true })}
            />
            <Metric
              label="Gap to target"
              value={h.gap_monthly_cents ? eur(h.gap_monthly_cents, { compact: true }) : "On track"}
              tone={h.gap_monthly_cents ? "danger" : "success"}
            />
          </div>
          <div>
            <div className="text-muted-foreground mb-2 flex items-center justify-between text-xs">
              <span>Savings rate</span>
              <span className="flex items-center gap-1">
                <Target className="size-3" /> target {percent(target)}
              </span>
            </div>
            <div className="bg-muted relative h-3 rounded-full">
              <div
                className="bg-primary/30 absolute inset-y-0 left-0 rounded-full"
                style={{ width: `${Math.max(0, (projected / max) * 100)}%` }}
              />
              <div
                className="bg-primary absolute inset-y-0 left-0 rounded-full"
                style={{ width: `${Math.max(0, (rate / max) * 100)}%` }}
              />
              <div
                className="bg-foreground absolute -top-1 -bottom-1 w-0.5 rounded"
                style={{ left: `${(target / max) * 100}%` }}
              />
            </div>
            <div className="mt-2 flex items-center justify-between text-sm">
              <span>
                Now <b className="tabular">{percent(h.savings_rate)}</b>
              </span>
              <span className="text-muted-foreground">
                With all findings{" "}
                <b className="text-primary tabular">{percent(h.projected_rate)}</b>
              </span>
            </div>
          </div>
        </div>
      </div>
    </Card>
  );
}

function Metric({
  label,
  value,
  tone,
}: {
  label: string;
  value: string;
  tone?: "danger" | "success";
}) {
  return (
    <div className="bg-muted/50 rounded-xl p-3">
      <div className="text-muted-foreground text-xs">{label}</div>
      <div
        className={cn(
          "tabular mt-1 font-semibold",
          tone === "danger" && "text-danger",
          tone === "success" && "text-success",
        )}
      >
        {value}
      </div>
    </div>
  );
}

function FindingsPanel({ data }: { data: SavingsOverview }) {
  const findings = data.findings ?? [];
  return (
    <Card>
      <Tabs defaultValue="open">
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 pt-5">
          <div>
            <h3 className="text-[15px] font-semibold tracking-tight">Findings</h3>
            <p className="text-muted-foreground text-[13px]">
              Ranked by estimated savings per year
            </p>
          </div>
          <TabsList>
            <TabsTrigger value="open">
              <ListChecks /> Open <Badge tone="primary">{findings.length}</Badge>
            </TabsTrigger>
            <TabsTrigger value="done">
              <CheckCircle2 /> Done {data.done?.length ? <Badge>{data.done.length}</Badge> : null}
            </TabsTrigger>
            <TabsTrigger value="hidden">
              <AlarmClock /> Hidden
            </TabsTrigger>
          </TabsList>
        </div>
        <TabsContent value="open" className="p-5 pt-4">
          {findings.length === 0 ? (
            <div className="text-muted-foreground rounded-xl border border-dashed p-10 text-center text-sm">
              <ThumbsUp className="text-success mx-auto mb-2 size-8" />
              No open findings. Nice work!
            </div>
          ) : (
            <div className="grid gap-3">
              {findings.map((f, i) => (
                <FindingCard key={f.key} finding={f} rank={i + 1} />
              ))}
            </div>
          )}
        </TabsContent>
        <TabsContent value="done" className="p-5 pt-4">
          {(data.done ?? []).length === 0 ? (
            <p className="text-muted-foreground py-8 text-center text-sm">
              Mark a finding as done to track how much you actually save over the following 3
              months.
            </p>
          ) : (
            <div className="grid gap-3">
              {data.done!.map((f) => (
                <DoneCard key={f.key} finding={f} />
              ))}
            </div>
          )}
        </TabsContent>
        <TabsContent value="hidden" className="p-5 pt-4">
          <HiddenList snoozed={data.snoozed ?? []} dismissed={data.dismissed ?? []} />
        </TabsContent>
      </Tabs>
    </Card>
  );
}

function FindingCard({ finding: f, rank }: { finding: Finding; rank: number }) {
  const [open, setOpen] = useState(false);
  const state = useFindingState();
  const meta = RULE_META[f.rule] ?? { label: f.rule, icon: BadgePercent, color: "#6366f1" };
  return (
    <div
      className="group bg-card rounded-2xl border transition-shadow hover:shadow-[var(--shadow-card)]"
      data-testid="finding"
    >
      <button
        type="button"
        onClick={() => setOpen(!open)}
        className="flex w-full items-start gap-4 p-4 text-left"
      >
        <div
          className="grid size-10 shrink-0 place-items-center rounded-xl"
          style={{
            background: `color-mix(in oklch, ${meta.color} 14%, transparent)`,
            color: meta.color,
          }}
        >
          <meta.icon className="size-5" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-muted-foreground tabular text-xs">#{rank}</span>
            <span className="font-semibold">{f.title}</span>
            <Badge tone="outline">{meta.label}</Badge>
          </div>
          <p className="text-muted-foreground mt-1 text-sm">{f.reason}</p>
        </div>
        <div className="shrink-0 text-right">
          <div className="text-success tabular text-lg font-semibold">
            {eur(f.yearly_cents, { compact: true })}
          </div>
          <div className="text-muted-foreground text-xs">
            per year · {eur(f.monthly_cents, { compact: true })}/mo
          </div>
        </div>
        <ChevronDown
          className={cn(
            "text-muted-foreground mt-1 size-4 shrink-0 transition-transform",
            open && "rotate-180",
          )}
        />
      </button>
      {open && (
        <div className="animate-in border-t px-4 pt-3 pb-4">
          <div className="bg-muted/60 mb-3 flex items-center gap-2 rounded-xl px-3 py-2 font-mono text-xs">
            <Calculator className="text-muted-foreground size-3.5 shrink-0" />
            {f.formula}
          </div>
          <FindingTransactions ids={f.tx_ids} title={f.title} />
        </div>
      )}
      <div className="flex flex-wrap items-center gap-1 border-t px-3 py-2">
        <Button
          size="sm"
          variant="ghost"
          onClick={() => state.mutate({ key: f.key, action: "done" })}
        >
          <CheckCircle2 /> Mark as done
        </Button>
        <Button
          size="sm"
          variant="ghost"
          onClick={() => state.mutate({ key: f.key, action: "snoozed" })}
        >
          <AlarmClock /> Snooze 3 months
        </Button>
        <Button
          size="sm"
          variant="ghost"
          className="text-muted-foreground ml-auto"
          onClick={() => state.mutate({ key: f.key, action: "dismissed" })}
        >
          <X /> Dismiss
        </Button>
      </div>
    </div>
  );
}

function FindingTransactions({ ids, title }: { ids: number[]; title: string }) {
  const { data } = useTransactions({ ids, limit: 8, sort: "booked_on", desc: true });
  const drill = useDrilldown();
  if (!data) return <Skeleton className="h-24" />;
  return (
    <div>
      <div className="overflow-hidden rounded-xl border">
        {data.rows.map((t) => (
          <div
            key={t.id}
            className="flex items-center gap-3 border-b px-3 py-1.5 text-[13px] last:border-0"
          >
            <span className="text-muted-foreground tabular w-20">{formatDate(t.booked_on)}</span>
            <span className="min-w-0 flex-1 truncate capitalize">
              {t.merchant_normalized.toLowerCase()}
            </span>
            <ColorDot color={t.category_color} />
            <span className="text-muted-foreground hidden w-40 truncate sm:block">
              {t.category_path}
            </span>
            <span className="tabular w-24 text-right font-medium">{eur(t.amount_cents)}</span>
          </div>
        ))}
      </div>
      <Button variant="link" size="sm" className="mt-2" onClick={() => drill({ ids, title })}>
        Open all {pluralize(data.total, "transaction")} →
      </Button>
    </div>
  );
}

function DoneCard({ finding: f }: { finding: Finding }) {
  const state = useFindingState();
  const tracked = f.months_tracked ?? 0;
  return (
    <div className="flex flex-wrap items-center gap-4 rounded-2xl border p-4">
      <CheckCircle2 className="text-success size-5" />
      <div className="min-w-0 flex-1">
        <div className="font-medium">{f.title}</div>
        <div className="text-muted-foreground text-xs">
          Marked done {formatDate(f.marked_on)} · baseline {eur(f.baseline_monthly_cents)}/mo
          {tracked > 0 &&
            ` · now ${eur(f.after_monthly_cents)}/mo over ${pluralize(tracked, "month")}`}
        </div>
      </div>
      <div className="text-right">
        {f.realized_yearly_cents !== null && f.realized_yearly_cents !== undefined ? (
          <>
            <div
              className={cn(
                "tabular font-semibold",
                f.realized_yearly_cents >= 0 ? "text-success" : "text-danger",
              )}
            >
              {eur(f.realized_yearly_cents, { sign: true, compact: true })}/yr
            </div>
            <div className="text-muted-foreground text-xs">realized</div>
          </>
        ) : (
          <Badge tone="neutral">Tracking starts next month</Badge>
        )}
      </div>
      <Tooltip content="Reopen">
        <Button
          size="icon-sm"
          variant="ghost"
          onClick={() => state.mutate({ key: f.key, action: "reset" })}
        >
          <RotateCcw />
        </Button>
      </Tooltip>
    </div>
  );
}

function HiddenList({ snoozed, dismissed }: { snoozed: Finding[]; dismissed: Finding[] }) {
  const state = useFindingState();
  const rows = [
    ...snoozed.map((f) => ({ f, label: `Snoozed until ${formatDate(f.until)}` })),
    ...dismissed.map((f) => ({ f, label: "Dismissed" })),
  ];
  if (!rows.length)
    return (
      <p className="text-muted-foreground py-8 text-center text-sm">
        Nothing snoozed or dismissed.
      </p>
    );
  return (
    <div className="divide-y rounded-2xl border">
      {rows.map(({ f, label }) => (
        <div key={f.key} className="flex items-center gap-3 px-4 py-2.5 text-sm">
          <span className="min-w-0 flex-1 truncate">{f.title}</span>
          <Badge>{label}</Badge>
          <span className="text-muted-foreground tabular w-20 text-right">
            {eur(f.yearly_cents, { compact: true })}
          </span>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => state.mutate({ key: f.key, action: "reset" })}
          >
            Restore
          </Button>
        </div>
      ))}
    </div>
  );
}

function WhatIf({ data }: { data: SavingsOverview }) {
  const h = data.headline!;
  const cats = data.what_if ?? [];
  const [cuts, setCuts] = useState<Record<string, number>>({});
  const saved = cats.reduce((s, c) => s + c.monthly_cents * (cuts[c.category] ?? 0), 0);
  const income = h.income_monthly_cents;
  const rate = income > 0 ? (income - h.spending_monthly_cents + saved) / income : null;
  const reached = rate !== null && rate >= h.target_rate;
  return (
    <Card>
      <CardHeader
        title={
          <span className="flex items-center gap-2">
            <Calculator className="text-primary size-4" /> What-if simulator
          </span>
        }
        description="Cut discretionary categories and see your savings rate change live."
        action={
          Object.keys(cuts).length > 0 && (
            <Button size="sm" variant="ghost" onClick={() => setCuts({})}>
              Reset
            </Button>
          )
        }
      />
      <CardBody className="grid gap-4">
        <div
          className={cn(
            "rounded-2xl p-4 text-center transition-colors",
            reached ? "bg-success-soft" : "bg-primary-soft",
          )}
        >
          <div className="text-muted-foreground text-xs">Projected savings rate</div>
          <div
            className={cn(
              "tabular text-3xl font-semibold",
              reached ? "text-success" : "text-primary",
            )}
            data-testid="whatif-rate"
          >
            {percent(rate, 1)}
          </div>
          <div className="text-muted-foreground mt-1 text-xs">
            +{eur(saved)}/mo · {eur(saved * 12, { compact: true })}/yr · target{" "}
            {percent(h.target_rate)}
          </div>
        </div>
        {cats.length === 0 && (
          <p className="text-muted-foreground text-center text-sm">
            No discretionary spending to simulate.
          </p>
        )}
        <div className="grid gap-4">
          {cats.map((c) => {
            const cut = cuts[c.category] ?? 0;
            return (
              <div key={c.category}>
                <div className="mb-1.5 flex items-center gap-2 text-sm">
                  <ColorDot color={c.color} />
                  <span className="flex-1 truncate">{c.category}</span>
                  <span className="text-muted-foreground tabular text-xs">
                    {eur(c.monthly_cents, { compact: true })}/mo
                  </span>
                  <span
                    className={cn(
                      "tabular w-10 text-right text-xs font-semibold",
                      cut > 0 && "text-primary",
                    )}
                  >
                    −{Math.round(cut * 100)}%
                  </span>
                </div>
                <Slider
                  value={[cut * 100]}
                  min={0}
                  max={50}
                  step={5}
                  onValueChange={([v]) => setCuts({ ...cuts, [c.category]: v / 100 })}
                  aria-label={`Cut ${c.category}`}
                />
              </div>
            );
          })}
        </div>
      </CardBody>
    </Card>
  );
}

function Subscriptions({ subs }: { subs: Subscription[] }) {
  const state = useFindingState();
  const drill = useDrilldown();
  const active = subs.filter((s) => s.active);
  const inactive = subs.filter((s) => !s.active);
  const total = active.reduce((s, x) => s + x.yearly_cents, 0);
  return (
    <Card>
      <CardHeader
        title={
          <span className="flex items-center gap-2">
            <Repeat className="text-primary size-4" /> Recurring payments
          </span>
        }
        description={`${pluralize(active.length, "active series")} · ${eur(total)} per year. Mark each as Keep or Review.`}
      />
      <CardBody className="pt-3">
        {subs.length === 0 ? (
          <p className="text-muted-foreground py-8 text-center text-sm">
            No recurring payments detected yet. Import at least three months.
          </p>
        ) : (
          <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
            {[...active, ...inactive].map((s) => (
              <div
                key={s.merchant}
                className={cn(
                  "flex flex-col gap-3 rounded-2xl border p-4 transition-colors",
                  !s.active && "opacity-60",
                  s.mark === "keep" && "border-success/40 bg-success-soft/30",
                  s.mark === "review" && "border-warning/50 bg-warning-soft/40",
                )}
              >
                <div className="flex items-start gap-3">
                  <div className="bg-muted grid size-9 shrink-0 place-items-center rounded-xl text-xs font-semibold">
                    {s.merchant.slice(0, 2)}
                  </div>
                  <button
                    type="button"
                    className="min-w-0 flex-1 text-left"
                    onClick={() => drill({ ids: s.tx_ids, title: `${s.merchant} charges` })}
                  >
                    <div className="hover:text-primary truncate font-medium capitalize">
                      {s.merchant.toLowerCase()}
                    </div>
                    <div className="text-muted-foreground text-xs">
                      {s.category} · {s.period} · {s.count} charges
                    </div>
                  </button>
                  <div className="text-right">
                    <div className="tabular font-semibold">
                      {eur(s.yearly_cents, { compact: true })}
                    </div>
                    <div className="text-muted-foreground text-[11px]">per year</div>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-1.5 text-xs">
                  <Badge tone="outline">
                    <CircleDollarSign className="size-3" /> {eur(s.last_amount_cents)}
                  </Badge>
                  {s.active ? (
                    <Badge tone="outline">
                      <Landmark className="size-3" /> next {formatDate(s.next_expected)}
                    </Badge>
                  ) : (
                    <Badge>ended {formatDate(s.last_date)}</Badge>
                  )}
                  {s.price_increase_cents > 0 && (
                    <Badge tone="danger">
                      <TrendingUp className="size-3" /> +{eur(s.price_increase_cents)} since{" "}
                      {formatMonth(s.first_date.slice(0, 7))}
                    </Badge>
                  )}
                </div>
                {s.active && (
                  <div className="flex gap-1.5">
                    <Button
                      size="sm"
                      variant={s.mark === "keep" ? "default" : "outline"}
                      className="flex-1"
                      onClick={() =>
                        state.mutate({
                          key: `sub:${s.merchant}`,
                          action: s.mark === "keep" ? "reset" : "keep",
                        })
                      }
                    >
                      <ThumbsUp /> Keep
                    </Button>
                    <Button
                      size="sm"
                      variant={s.mark === "review" ? "default" : "outline"}
                      className="flex-1"
                      onClick={() =>
                        state.mutate({
                          key: `sub:${s.merchant}`,
                          action: s.mark === "review" ? "reset" : "review",
                        })
                      }
                    >
                      <ListChecks /> Review
                    </Button>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </CardBody>
    </Card>
  );
}
