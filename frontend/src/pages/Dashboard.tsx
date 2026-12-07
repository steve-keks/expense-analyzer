import type { EChartsOption } from "echarts";
import {
  ArrowDownRight,
  ArrowUpRight,
  BarChart3,
  CalendarClock,
  LayoutGrid,
  PiggyBank,
  TrendingDown,
  TrendingUp,
  Upload,
  Wallet,
} from "lucide-react";
import { useMemo, useState } from "react";
import { useDashboard, useSavings } from "@/api/hooks";
import type { Dashboard, Subscription } from "@/api/types";
import { EChart, useChartTheme } from "@/components/charts/EChart";
import { FilterBar } from "@/components/FilterBar";
import { EmptyState, PageBody, PageHeader } from "@/components/Layout";
import {
  Badge,
  Card,
  CardBody,
  CardHeader,
  ColorDot,
  LinkButton,
  Segmented,
  Skeleton,
  Tooltip,
} from "@/components/ui/primitives";
import { useFilters } from "@/hooks/useFilters";
import { useDrilldown } from "@/lib/drilldown";
import { cn, escapeHtml, eur, formatDate, formatMonth, percent } from "@/lib/utils";

export default function DashboardPage() {
  const { api } = useFilters();
  const { data, isLoading, isFetching } = useDashboard(api);

  return (
    <>
      <PageHeader
        title="Dashboard"
        description="Where your money goes, what changed, and what repeats."
        actions={
          <LinkButton to="/import" variant="outline" size="sm">
            <Upload /> Import CSV
          </LinkButton>
        }
      >
        <FilterBar />
      </PageHeader>
      <PageBody className={cn("transition-opacity", isFetching && !isLoading && "opacity-70")}>
        {isLoading || !data ? (
          <DashboardSkeleton />
        ) : data.empty ? (
          <EmptyState
            icon={Upload}
            title="No transactions in this view yet"
            description="Import a CSV export from your bank to get started, or widen the date range and filters."
            action={
              <LinkButton to="/import">
                <Upload /> Import your first CSV
              </LinkButton>
            }
          />
        ) : (
          <div className="grid gap-5">
            <KpiStrip data={data} />
            <div className="grid gap-5 xl:grid-cols-3">
              <MonthlyTrend data={data} className="xl:col-span-2" />
              <MonthVsAverage data={data} />
            </div>
            <div className="grid gap-5 xl:grid-cols-2">
              <CategoryBreakdown data={data} />
              <CashFlow data={data} />
            </div>
            <div className="grid gap-5 xl:grid-cols-5">
              <Merchants data={data} className="xl:col-span-3" />
              <Recurring className="xl:col-span-2" />
            </div>
          </div>
        )}
      </PageBody>
    </>
  );
}

function DashboardSkeleton() {
  return (
    <div className="grid gap-5">
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <Skeleton key={i} className="h-32 rounded-2xl" />
        ))}
      </div>
      <Skeleton className="h-96 rounded-2xl" />
      <div className="grid gap-5 lg:grid-cols-2">
        <Skeleton className="h-80 rounded-2xl" />
        <Skeleton className="h-80 rounded-2xl" />
      </div>
    </div>
  );
}

// --- KPI strip ----------------------------------------------------------------------

function Delta({
  current,
  average,
  goodWhenUp,
  format = (v: number) => eur(v, { compact: true }),
}: {
  current: number | null;
  average: number | null;
  goodWhenUp: boolean;
  format?: (v: number) => string;
}) {
  if (current === null || average === null) {
    return <span className="text-muted-foreground text-xs">No earlier months yet</span>;
  }
  const diff = current - average;
  const up = diff >= 0;
  const good = up === goodWhenUp;
  const Icon = up ? ArrowUpRight : ArrowDownRight;
  return (
    <span className="text-muted-foreground flex items-center gap-1.5 text-xs">
      <span
        className={cn(
          "inline-flex items-center gap-0.5 rounded-full px-1.5 py-0.5 font-medium",
          good ? "bg-success-soft text-success" : "bg-danger-soft text-danger",
        )}
      >
        <Icon className="size-3" />
        {format(Math.abs(diff))}
      </span>
      vs. 12-mo avg {format(average)}
    </span>
  );
}

function KpiTile({
  label,
  value,
  icon: Icon,
  accent,
  footer,
  onClick,
}: {
  label: string;
  value: string;
  icon: typeof Wallet;
  accent: string;
  footer: React.ReactNode;
  onClick?: () => void;
}) {
  return (
    <Card
      className={cn(
        "group relative overflow-hidden p-5 transition-all",
        onClick && "cursor-pointer hover:-translate-y-0.5 hover:shadow-[var(--shadow-pop)]",
      )}
      onClick={onClick}
    >
      <div
        className="pointer-events-none absolute -top-10 -right-10 size-32 rounded-full opacity-[0.08] blur-2xl transition-opacity group-hover:opacity-20"
        style={{ background: accent }}
      />
      <div className="flex items-center justify-between">
        <span className="text-muted-foreground text-[13px] font-medium">{label}</span>
        <span
          className="grid size-8 place-items-center rounded-xl"
          style={{ background: `color-mix(in oklch, ${accent} 14%, transparent)`, color: accent }}
        >
          <Icon className="size-4" />
        </span>
      </div>
      <div className="tabular mt-2 text-[26px] font-semibold tracking-tight">{value}</div>
      <div className="mt-2">{footer}</div>
    </Card>
  );
}

function KpiStrip({ data }: { data: Dashboard }) {
  const k = data.kpis!;
  const drill = useDrilldown();
  return (
    <div>
      <div className="text-muted-foreground mb-3 flex items-center gap-2 text-sm">
        <CalendarClock className="size-4" />
        <span>
          Showing <b className="text-foreground font-semibold">{formatMonth(k.month, true)}</b>
          {k.avg_months > 0 && ` compared with the ${k.avg_months}-month average before it`}
        </span>
      </div>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiTile
          label="Income"
          value={eur(k.income_cents)}
          icon={Wallet}
          accent="#10b981"
          onClick={() => drill({ month: k.month, flow: "income" })}
          footer={<Delta current={k.income_cents} average={k.avg_income_cents} goodWhenUp />}
        />
        <KpiTile
          label="Spending"
          value={eur(k.spending_cents)}
          icon={TrendingDown}
          accent="#f43f5e"
          onClick={() => drill({ month: k.month, flow: "expense" })}
          footer={
            <Delta current={k.spending_cents} average={k.avg_spending_cents} goodWhenUp={false} />
          }
        />
        <KpiTile
          label="Savings rate"
          value={percent(k.savings_rate)}
          icon={PiggyBank}
          accent="#6366f1"
          onClick={() => drill({ month: k.month })}
          footer={
            <Delta
              current={k.savings_rate}
              average={k.avg_savings_rate}
              goodWhenUp
              format={(v) => `${(v * 100).toFixed(0)} pp`}
            />
          }
        />
        <KpiTile
          label="Net"
          value={eur(k.net_cents, { sign: true })}
          icon={TrendingUp}
          accent="#0ea5e9"
          onClick={() => drill({ month: k.month })}
          footer={<Delta current={k.net_cents} average={k.avg_net_cents} goodWhenUp />}
        />
      </div>
    </div>
  );
}

// --- Monthly trend ------------------------------------------------------------------

function MonthlyTrend({ data, className }: { data: Dashboard; className?: string }) {
  const theme = useChartTheme();
  const drill = useDrilldown();
  const m = data.monthly!;
  const top = m.series.slice(0, 9);
  const rest = m.series.slice(9);
  const series = [
    ...top,
    ...(rest.length
      ? [
          {
            id: -1,
            name: "Everything else",
            color: "#a1a1aa",
            total_cents: 0,
            values: m.months.map((_, i) => rest.reduce((s, r) => s + r.values[i], 0)),
          },
        ]
      : []),
  ];
  const option: EChartsOption = {
    grid: { left: 8, right: 8, top: 40, bottom: 8, containLabel: true },
    legend: {
      top: 0,
      left: 0,
      type: "scroll",
      icon: "circle",
      itemWidth: 8,
      itemHeight: 8,
      textStyle: { color: theme.muted, fontSize: 11 },
    },
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "shadow", shadowStyle: { color: theme.grid } },
      ...theme.tooltip,
      valueFormatter: (v) => eur(Number(v) * 100),
      order: "valueDesc",
    },
    xAxis: {
      type: "category",
      data: m.months.map((x) => formatMonth(x)),
      axisLine: { lineStyle: { color: theme.grid } },
      axisTick: { show: false },
      axisLabel: { color: theme.muted, fontSize: 11 },
    },
    yAxis: {
      type: "value",
      splitLine: { lineStyle: { color: theme.grid } },
      axisLabel: {
        color: theme.muted,
        fontSize: 11,
        formatter: (v: number) => eur(v * 100, { compact: true }),
      },
    },
    series: [
      ...series.map((s) => ({
        name: s.name,
        type: "bar" as const,
        stack: "spend",
        barMaxWidth: 34,
        itemStyle: { color: s.color },
        emphasis: { focus: "series" as const },
        data: s.values.map((v) => v / 100),
      })),
      {
        name: "Income",
        type: "line" as const,
        data: m.income.map((v) => v / 100),
        smooth: 0.3,
        symbol: "circle",
        symbolSize: 6,
        lineStyle: { width: 2.5, color: "#10b981" },
        itemStyle: { color: "#10b981", borderColor: theme.card, borderWidth: 2 },
        z: 10,
      },
    ],
  };
  // Round the top corners of the top-most bar segment for a softer look.
  (option.series as { itemStyle?: Record<string, unknown> }[])[series.length - 1].itemStyle = {
    color: series[series.length - 1]?.color,
    borderRadius: [6, 6, 0, 0],
  };
  return (
    <Card className={className}>
      <CardHeader
        title="Monthly trend"
        description="Spending by category, with income as a line. Click a bar to see its transactions."
      />
      <CardBody className="pt-3">
        <EChart
          option={option}
          height={340}
          onClick={(p) => {
            const month = m.months[p.dataIndex as number];
            const s = series.find((x) => x.name === p.seriesName);
            if (p.seriesName === "Income") drill({ month, flow: "income" });
            else if (s && s.id > 0) drill({ month, category: s.id });
            else drill({ month, flow: "expense" });
          }}
        />
      </CardBody>
    </Card>
  );
}

// --- Month vs. average --------------------------------------------------------------

function MonthVsAverage({ data }: { data: Dashboard }) {
  const theme = useChartTheme();
  const drill = useDrilldown();
  const rows = data.month_vs_average.filter((r) => Math.abs(r.diff_cents) >= 100).slice(0, 14);
  const sorted = [...rows].sort((a, b) => a.diff_cents - b.diff_cents);
  const month = data.kpis!.month;
  const option: EChartsOption = {
    grid: { left: 8, right: 16, top: 8, bottom: 8, containLabel: true },
    tooltip: {
      trigger: "item",
      ...theme.tooltip,
      formatter: (p: unknown) => {
        const r = sorted[(p as { dataIndex: number }).dataIndex];
        return `<b>${escapeHtml(r.name)}</b><br/>This month: ${eur(r.current_cents)}<br/>6-mo average: ${eur(
          r.average_cents,
        )}<br/>Difference: <b>${eur(r.diff_cents, { sign: true })}</b>`;
      },
    },
    xAxis: {
      type: "value",
      splitLine: { lineStyle: { color: theme.grid } },
      axisLabel: {
        color: theme.muted,
        fontSize: 10,
        formatter: (v: number) => eur(v * 100, { compact: true }),
      },
    },
    yAxis: {
      type: "category",
      data: sorted.map((r) => r.name),
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: theme.text, fontSize: 11 },
    },
    series: [
      {
        type: "bar",
        barMaxWidth: 16,
        data: sorted.map((r) => ({
          value: r.diff_cents / 100,
          itemStyle: {
            color: r.diff_cents > 0 ? "#f43f5e" : "#10b981",
            borderRadius: r.diff_cents > 0 ? [0, 5, 5, 0] : [5, 0, 0, 5],
          },
        })),
      },
    ],
  };
  return (
    <Card>
      <CardHeader
        title="This month vs. average"
        description={`${formatMonth(month, true)} minus the 6-month average`}
      />
      <CardBody className="pt-3">
        {sorted.length ? (
          <EChart
            option={option}
            height={340}
            onClick={(p) => drill({ month, category: sorted[p.dataIndex as number].id })}
          />
        ) : (
          <div className="text-muted-foreground grid h-[340px] place-items-center text-sm">
            Needs at least one earlier month to compare.
          </div>
        )}
      </CardBody>
    </Card>
  );
}

// --- Category breakdown -------------------------------------------------------------

function CategoryBreakdown({ data }: { data: Dashboard }) {
  const theme = useChartTheme();
  const drill = useDrilldown();
  const [mode, setMode] = useState<"treemap" | "bars">("treemap");
  const total = data.categories.reduce((s, c) => s + c.value, 0);
  const option: EChartsOption =
    mode === "treemap"
      ? {
          tooltip: {
            ...theme.tooltip,
            formatter: (p: unknown) => {
              const info = p as { name: string; value: number; treePathInfo: { name: string }[] };
              const path = info.treePathInfo
                .map((x) => x.name)
                .filter(Boolean)
                .join(" › ");
              return `<b>${escapeHtml(path)}</b><br/>${eur(info.value)} · ${percent(info.value / total, 1)}`;
            },
          },
          series: [
            {
              type: "treemap",
              roam: false,
              nodeClick: false,
              breadcrumb: { show: false },
              width: "100%",
              height: "100%",
              top: 0,
              left: 0,
              itemStyle: { borderColor: theme.card, borderWidth: 2, gapWidth: 2, borderRadius: 8 },
              label: {
                show: true,
                formatter: (p: unknown) => {
                  const info = p as { name: string; value: number };
                  return `{n|${info.name}}\n{v|${eur(info.value, { compact: true })}}`;
                },
                rich: {
                  n: { fontSize: 12, fontWeight: 600, color: "#fff", lineHeight: 16 },
                  v: { fontSize: 11, color: "rgba(255,255,255,0.85)", lineHeight: 16 },
                },
              },
              upperLabel: { show: false },
              levels: [
                { itemStyle: { borderWidth: 3, gapWidth: 3, borderColor: theme.card } },
                { colorSaturation: [0.45, 0.7], itemStyle: { gapWidth: 1, borderWidth: 1 } },
              ],
              data: data.categories.map((c) => ({
                name: c.name,
                value: c.value,
                id: `top-${c.id}`,
                itemStyle: { color: c.color },
                children: c.children.map((ch) => ({
                  name: ch.name,
                  value: ch.value,
                  id: `sub-${ch.id ?? c.id}`,
                })),
              })),
            },
          ],
        }
      : {
          grid: { left: 8, right: 60, top: 4, bottom: 4, containLabel: true },
          tooltip: { ...theme.tooltip, valueFormatter: (v) => eur(Number(v) * 100) },
          xAxis: { type: "value", show: false },
          yAxis: {
            type: "category",
            inverse: true,
            data: data.categories.map((c) => c.name),
            axisLine: { show: false },
            axisTick: { show: false },
            axisLabel: { color: theme.text, fontSize: 11 },
          },
          series: [
            {
              type: "bar",
              barMaxWidth: 14,
              label: {
                show: true,
                position: "right",
                color: theme.muted,
                fontSize: 11,
                formatter: (p: unknown) =>
                  eur((p as { value: number }).value * 100, { compact: true }),
              },
              data: data.categories.map((c) => ({
                value: c.value / 100,
                itemStyle: { color: c.color, borderRadius: [0, 5, 5, 0] },
              })),
            },
          ],
        };
  return (
    <Card>
      <CardHeader
        title="Category breakdown"
        description={`${eur(total)} spent in this period`}
        action={
          <Segmented
            value={mode}
            onChange={setMode}
            options={[
              { value: "treemap", label: <LayoutGrid /> },
              { value: "bars", label: <BarChart3 /> },
            ]}
          />
        }
      />
      <CardBody className="pt-3">
        <EChart
          option={option}
          height={Math.max(340, mode === "bars" ? data.categories.length * 26 : 340)}
          onClick={(p) => {
            if (mode === "bars") {
              drill({ category: data.categories[p.dataIndex as number].id });
              return;
            }
            const id = String((p.data as { id?: string })?.id ?? "");
            const [, num] = id.split("-");
            if (num) drill({ category: Number(num) });
          }}
        />
      </CardBody>
    </Card>
  );
}

// --- Cash flow (Sankey) -------------------------------------------------------------

function CashFlow({ data }: { data: Dashboard }) {
  const theme = useChartTheme();
  const drill = useDrilldown();
  const option: EChartsOption = {
    tooltip: {
      ...theme.tooltip,
      formatter: (p: unknown) => {
        const info = p as {
          dataType: string;
          name: string;
          value: number;
          data: { source?: string; target?: string };
        };
        return info.dataType === "edge"
          ? `${escapeHtml(info.data.source?.trim())} → ${escapeHtml(
              info.data.target?.trim(),
            )}<br/><b>${eur(info.value)}</b>`
          : `<b>${escapeHtml(info.name.trim())}</b><br/>${eur(info.value)}`;
      },
    },
    series: [
      {
        type: "sankey",
        left: 8,
        right: 110,
        top: 8,
        bottom: 8,
        nodeWidth: 10,
        nodeGap: 8,
        nodeAlign: "justify",
        draggable: false,
        emphasis: { focus: "adjacency" },
        lineStyle: { color: "gradient", opacity: 0.28, curveness: 0.5 },
        label: {
          color: theme.text,
          fontSize: 11,
          formatter: (p: unknown) => String((p as { name: string }).name).trim(),
        },
        itemStyle: { borderWidth: 0, borderRadius: 3 },
        data: data.sankey.nodes,
        links: data.sankey.links,
      },
    ],
  };
  const inc = data.totals?.income_cents ?? 0;
  const spent = data.totals?.spending_cents ?? 0;
  return (
    <Card>
      <CardHeader
        title="Cash flow"
        description={
          inc > 0
            ? `Income → needs & wants → categories. ${percent((inc - spent) / inc)} left for savings.`
            : "Income → needs & wants → categories"
        }
      />
      <CardBody className="pt-3">
        <EChart
          option={option}
          height={Math.max(340, data.categories.length * 22)}
          onClick={(p) => {
            const node = p.data as { category_id?: number; kind?: string };
            if (p.dataType === "node" && node?.category_id) drill({ category: node.category_id });
            else if (p.dataType === "node" && node?.kind === "income") drill({ flow: "income" });
          }}
        />
      </CardBody>
    </Card>
  );
}

// --- Merchants ----------------------------------------------------------------------

function Sparkline({ values, color }: { values: number[]; color: string }) {
  const points = useMemo(() => {
    const max = Math.max(...values, 1);
    const w = 96;
    const h = 24;
    const step = values.length > 1 ? w / (values.length - 1) : w;
    return values.map(
      (v, i) => `${(i * step).toFixed(1)},${(h - (v / max) * (h - 2) - 1).toFixed(1)}`,
    );
  }, [values]);
  if (values.length < 2) return null;
  return (
    <svg width="96" height="24" viewBox="0 0 96 24" className="overflow-visible">
      <polyline
        points={`0,24 ${points.join(" ")} 96,24`}
        fill={color}
        fillOpacity={0.12}
        stroke="none"
      />
      <polyline
        points={points.join(" ")}
        fill="none"
        stroke={color}
        strokeWidth={1.6}
        strokeLinejoin="round"
        strokeLinecap="round"
      />
    </svg>
  );
}

function Merchants({ data, className }: { data: Dashboard; className?: string }) {
  const drill = useDrilldown();
  return (
    <Card className={className}>
      <CardHeader title="Top merchants" description="Who gets the most money, and how often" />
      <CardBody className="px-2 pt-3 pb-2">
        <div className="max-h-[460px] scrollbar-thin overflow-auto">
          <table className="w-full text-sm">
            <thead className="bg-card text-muted-foreground sticky top-0 text-left text-[11px] tracking-wide uppercase">
              <tr>
                <th className="px-3 py-2 font-medium">Merchant</th>
                <th className="hidden px-3 py-2 font-medium sm:table-cell">Trend</th>
                <th className="px-3 py-2 text-right font-medium">Count</th>
                <th className="px-3 py-2 text-right font-medium">Total</th>
              </tr>
            </thead>
            <tbody>
              {data.merchants.map((m, i) => (
                <tr
                  key={m.merchant}
                  className="group border-border/60 hover:bg-muted/60 cursor-pointer border-t transition-colors"
                  onClick={() => drill({ merchant: m.merchant })}
                >
                  <td className="px-3 py-2">
                    <div className="flex items-center gap-3">
                      <span className="text-muted-foreground tabular w-5 text-right text-xs">
                        {i + 1}
                      </span>
                      <div
                        className="grid size-8 shrink-0 place-items-center rounded-lg text-[11px] font-semibold text-white"
                        style={{ background: m.color }}
                      >
                        {m.merchant.slice(0, 2)}
                      </div>
                      <div className="min-w-0">
                        <div className="truncate font-medium capitalize">
                          {m.merchant.toLowerCase()}
                        </div>
                        <div className="text-muted-foreground text-xs">
                          {m.category} · last {formatDate(m.last_date)}
                        </div>
                      </div>
                    </div>
                  </td>
                  <td className="hidden px-3 py-2 sm:table-cell">
                    <Sparkline values={m.sparkline} color={m.color} />
                  </td>
                  <td className="text-muted-foreground tabular px-3 py-2 text-right">
                    <Tooltip content={`Average ${eur(m.average_cents)}`}>
                      <span>{m.count}×</span>
                    </Tooltip>
                  </td>
                  <td className="tabular px-3 py-2 text-right font-semibold">
                    {eur(m.total_cents)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </CardBody>
    </Card>
  );
}

// --- Recurring ----------------------------------------------------------------------

function Recurring({ className }: { className?: string }) {
  const { data } = useSavings();
  const drill = useDrilldown();
  const subs = (data?.subscriptions ?? []).filter((s) => s.active);
  const months = useMemo(() => {
    const now = new Date();
    return Array.from({ length: 12 }, (_, i) => {
      const d = new Date(now.getFullYear(), now.getMonth() + i, 1);
      return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
    });
  }, []);
  const yearly = subs.reduce((s, x) => s + x.yearly_cents, 0);
  const charges = (s: Subscription) => {
    const step = s.period === "monthly" ? 1 : s.period === "quarterly" ? 3 : 12;
    const next = s.next_expected.slice(0, 7);
    const set = new Set<string>();
    const [y, m] = next.split("-").map(Number);
    for (let i = 0; i < 24; i += step) {
      const d = new Date(y, m - 1 + i, 1);
      set.add(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`);
    }
    return set;
  };
  return (
    <Card className={className}>
      <CardHeader
        title="Recurring payments"
        description={
          subs.length
            ? `${subs.length} detected · ${eur(yearly)} per year`
            : "Subscriptions and bills detected from repeating charges"
        }
        action={
          <LinkButton to="/savings" variant="ghost" size="sm">
            Review
          </LinkButton>
        }
      />
      <CardBody className="pt-3">
        {subs.length === 0 ? (
          <div className="text-muted-foreground grid h-60 place-items-center text-center text-sm">
            Import at least three months to detect subscriptions.
          </div>
        ) : (
          <div className="max-h-[420px] scrollbar-thin overflow-auto">
            <div className="grid grid-cols-[minmax(0,1fr)_repeat(12,14px)_auto] items-center gap-x-1.5 gap-y-2.5 text-sm">
              <div />
              {months.map((m) => (
                <div key={m} className="text-muted-foreground text-center text-[9px] uppercase">
                  {formatMonth(m)[0]}
                </div>
              ))}
              <div />
              {subs.map((s) => {
                const set = charges(s);
                return (
                  <div key={s.merchant} className="contents">
                    <button
                      type="button"
                      onClick={() => drill({ ids: s.tx_ids, title: `${s.merchant} charges` })}
                      className="min-w-0 text-left"
                    >
                      <div className="hover:text-primary truncate font-medium capitalize">
                        {s.merchant.toLowerCase()}
                      </div>
                      <div className="text-muted-foreground text-[11px]">
                        {eur(s.last_amount_cents)} {s.period} · next {formatDate(s.next_expected)}
                      </div>
                    </button>
                    {months.map((m) => (
                      <Tooltip
                        key={m}
                        content={
                          set.has(m) ? `${formatMonth(m, true)}: ${eur(s.last_amount_cents)}` : null
                        }
                      >
                        <span
                          className={cn(
                            "mx-auto block size-3 rounded-full",
                            set.has(m) ? "bg-primary" : "bg-muted",
                            set.has(m) && m === months[0] && "ring-primary/30 ring-2",
                          )}
                        />
                      </Tooltip>
                    ))}
                    <div className="pl-2 text-right">
                      <div className="tabular font-semibold">
                        {eur(s.yearly_cents, { compact: true })}
                      </div>
                      {s.price_increase_cents > 0 && (
                        <Badge tone="danger" className="mt-0.5">
                          <TrendingUp className="size-3" /> price up
                        </Badge>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
            <p className="text-muted-foreground mt-4 flex items-center gap-2 text-[11px]">
              <ColorDot color="var(--color-primary)" /> expected charge in the next 12 months
            </p>
          </div>
        )}
      </CardBody>
    </Card>
  );
}
