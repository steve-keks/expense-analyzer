import {
  Bot,
  Building2,
  Download,
  FolderTree,
  GitMerge,
  Plus,
  Save,
  ShieldCheck,
  SlidersHorizontal,
  Trash2,
  Upload,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { client, unwrap } from "@/api/client";
import {
  useAccounts,
  useCategories,
  useInvalidateAll,
  useLlmStatus,
  usePreferences,
  useProfiles,
  useSavePreferences,
} from "@/api/hooks";
import type { Category, Preferences } from "@/api/types";
import { PageBody, PageHeader } from "@/components/Layout";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  Dialog,
  DialogContent,
  Field,
  Input,
  NativeSelect,
  Slider,
  Switch,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
  Tooltip,
} from "@/components/ui/primitives";
import { cn, parseEurInput, percent } from "@/lib/utils";

export default function SettingsPage() {
  return (
    <>
      <PageHeader title="Settings" description="Preferences, categories, accounts and your data." />
      <PageBody className="max-w-[1100px]">
        <Tabs defaultValue="preferences">
          <TabsList className="mb-5 flex-wrap">
            <TabsTrigger value="preferences">
              <SlidersHorizontal /> Preferences
            </TabsTrigger>
            <TabsTrigger value="categories">
              <FolderTree /> Categories
            </TabsTrigger>
            <TabsTrigger value="accounts">
              <Building2 /> Accounts
            </TabsTrigger>
            <TabsTrigger value="data">
              <ShieldCheck /> Data & backup
            </TabsTrigger>
            <TabsTrigger value="ai">
              <Bot /> Local AI
            </TabsTrigger>
          </TabsList>
          <TabsContent value="preferences">
            <PreferencesTab />
          </TabsContent>
          <TabsContent value="categories">
            <CategoriesTab />
          </TabsContent>
          <TabsContent value="accounts">
            <AccountsTab />
          </TabsContent>
          <TabsContent value="data">
            <DataTab />
          </TabsContent>
          <TabsContent value="ai">
            <AiTab />
          </TabsContent>
        </Tabs>
      </PageBody>
    </>
  );
}

// --- Preferences ---------------------------------------------------------------------

function PercentSlider({
  value,
  onChange,
  min = 0,
  max = 1,
  step = 0.01,
}: {
  value: number;
  onChange: (v: number) => void;
  min?: number;
  max?: number;
  step?: number;
}) {
  return (
    <div className="flex items-center gap-3">
      <Slider
        value={[value]}
        min={min}
        max={max}
        step={step}
        onValueChange={([v]) => onChange(v)}
      />
      <span className="tabular w-12 text-right text-sm font-semibold">{percent(value)}</span>
    </div>
  );
}

function PreferencesTab() {
  const { data } = usePreferences();
  const { data: categories = [] } = useCategories();
  const save = useSavePreferences();
  const [p, setP] = useState<Preferences | null>(null);
  useEffect(() => {
    if (data) setP(data);
  }, [data]);
  if (!p) return null;
  const tops = categories.filter((c) => c.parent_id === null && c.kind === "expense");
  const dirty = JSON.stringify(p) !== JSON.stringify(data);
  const set = <K extends keyof Preferences>(k: K, v: Preferences[K]) => setP({ ...p, [k]: v });
  const toggleProtected = (name: string) =>
    set(
      "protected_categories",
      p.protected_categories.includes(name)
        ? p.protected_categories.filter((x) => x !== name)
        : [...p.protected_categories, name],
    );
  return (
    <div className="grid gap-5">
      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader title="Targets" description="What the savings page measures you against" />
          <CardBody className="grid gap-5">
            <Field
              label="Savings rate target"
              hint="Share of net income you want to keep each month"
            >
              <PercentSlider
                value={p.savings_rate_target}
                max={0.6}
                onChange={(v) => set("savings_rate_target", v)}
              />
            </Field>
            <Field label="Analysis window" hint="Months used to annualize findings">
              <NativeSelect
                value={p.analysis_window_months}
                onChange={(e) => set("analysis_window_months", Number(e.target.value))}
              >
                {[3, 6, 12, 18, 24].map((m) => (
                  <option key={m} value={m}>
                    Last {m} months
                  </option>
                ))}
              </NativeSelect>
            </Field>
          </CardBody>
        </Card>
        <Card>
          <CardHeader
            title="Cut willingness"
            description="How much you're willing to cut, scales the estimates"
          />
          <CardBody className="grid gap-5">
            <Field label="Discretionary categories">
              <PercentSlider
                value={p.cut_willingness_discretionary}
                onChange={(v) => set("cut_willingness_discretionary", v)}
              />
            </Field>
            <Field label="Essential categories">
              <PercentSlider
                value={p.cut_willingness_essential}
                onChange={(v) => set("cut_willingness_essential", v)}
              />
            </Field>
          </CardBody>
        </Card>
      </div>
      <Card>
        <CardHeader
          title="Protected categories"
          description="Never suggested for cuts. Click to toggle."
        />
        <CardBody className="flex flex-wrap gap-2">
          {tops.map((c) => {
            const on = p.protected_categories.includes(c.name);
            return (
              <button
                key={c.id}
                type="button"
                onClick={() => toggleProtected(c.name)}
                className={cn(
                  "inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-[13px] transition-colors",
                  on
                    ? "border-primary/40 bg-primary-soft text-primary"
                    : "text-muted-foreground hover:bg-muted",
                )}
              >
                <span className="size-2 rounded-full" style={{ background: c.color }} />
                {c.name}
                {on && <ShieldCheck className="size-3.5" />}
              </button>
            );
          })}
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Rule thresholds" description="Fine-tune when savings rules fire" />
        <CardBody className="grid gap-5 md:grid-cols-2">
          <Field label="Small purchase threshold" hint="Purchases below this count as “small”">
            <Input
              defaultValue={(p.small_purchase_threshold_cents / 100).toString().replace(".", ",")}
              onBlur={(e) => {
                const cents = parseEurInput(e.target.value);
                if (cents !== null) set("small_purchase_threshold_cents", cents);
              }}
            />
          </Field>
          <Field label="Small purchases per month" hint="Minimum per merchant to flag">
            <Input
              type="number"
              min={1}
              value={p.small_purchase_min_per_month}
              onChange={(e) => set("small_purchase_min_per_month", Number(e.target.value))}
            />
          </Field>
          <Field label="Trend sensitivity" hint="Last 3 months vs. window average">
            <PercentSlider
              value={p.trend_sensitivity}
              max={0.5}
              onChange={(v) => set("trend_sensitivity", v)}
            />
          </Field>
          <Field label="Eating out share limit" hint="Of total food spending">
            <PercentSlider
              value={p.eating_out_share_limit}
              onChange={(v) => set("eating_out_share_limit", v)}
            />
          </Field>
          <Field label="Recurring amount tolerance">
            <PercentSlider
              value={p.recurring_amount_tolerance}
              max={0.3}
              onChange={(v) => set("recurring_amount_tolerance", v)}
            />
          </Field>
          <Field label="Recurring day tolerance" hint="± days around the interval">
            <Input
              type="number"
              min={0}
              max={10}
              value={p.recurring_day_tolerance}
              onChange={(e) => set("recurring_day_tolerance", Number(e.target.value))}
            />
          </Field>
          <Field label="Fixed bill increase limit" hint="Year over year">
            <PercentSlider
              value={p.fixed_bill_increase_limit}
              max={0.5}
              onChange={(v) => set("fixed_bill_increase_limit", v)}
            />
          </Field>
          <Field
            label="Own-account keywords"
            hint="Comma-separated names or IBANs that mark a transfer between your own accounts"
          >
            <Input
              defaultValue={p.own_account_terms.join(", ")}
              onBlur={(e) =>
                set(
                  "own_account_terms",
                  e.target.value
                    .split(",")
                    .map((x) => x.trim())
                    .filter(Boolean),
                )
              }
              placeholder="e.g. FI12 3456 7890 1234 56, Savings account"
            />
          </Field>
        </CardBody>
      </Card>
      <div
        className={cn(
          "bg-card/90 sticky bottom-4 flex items-center justify-end gap-3 rounded-2xl border p-3 shadow-[var(--shadow-pop)] backdrop-blur transition-all",
          !dirty && "pointer-events-none translate-y-4 opacity-0",
        )}
      >
        <span className="text-muted-foreground mr-auto pl-2 text-sm">You have unsaved changes</span>
        <Button variant="ghost" onClick={() => setP(data!)}>
          Discard
        </Button>
        <Button
          onClick={() => save.mutate(p, { onSuccess: () => toast.success("Preferences saved") })}
          loading={save.isPending}
        >
          <Save /> Save preferences
        </Button>
      </div>
    </div>
  );
}

// --- Categories ----------------------------------------------------------------------

function CategoriesTab() {
  const { data: categories = [] } = useCategories();
  const invalidate = useInvalidateAll();
  const [merge, setMerge] = useState<Category | null>(null);
  const [adding, setAdding] = useState<{ parent: number | null } | null>(null);
  const tree = useMemo(() => {
    const tops = categories.filter((c) => c.parent_id === null);
    return tops.map((t) => ({ top: t, children: categories.filter((c) => c.parent_id === t.id) }));
  }, [categories]);

  async function patch(id: number, body: Record<string, unknown>) {
    try {
      await unwrap(
        client.PATCH("/api/categories/{category_id}", {
          params: { path: { category_id: id } },
          body,
        }),
      );
      invalidate();
    } catch (e) {
      toast.error((e as Error).message);
    }
  }
  async function remove(c: Category) {
    try {
      await unwrap(
        client.DELETE("/api/categories/{category_id}", {
          params: { path: { category_id: c.id! } },
        }),
      );
      toast.success(`Deleted ${c.name}`);
      invalidate();
    } catch (e) {
      toast.error((e as Error).message);
    }
  }

  return (
    <div className="grid gap-4">
      <div className="flex items-center justify-between">
        <p className="text-muted-foreground text-sm">
          Two levels. Colors are used everywhere. Essential categories are protected from cut
          suggestions by default.
        </p>
        <Button size="sm" onClick={() => setAdding({ parent: null })}>
          <Plus /> Top-level category
        </Button>
      </div>
      <div className="grid gap-3 md:grid-cols-2">
        {tree.map(({ top, children }) => (
          <Card key={top.id} className="overflow-hidden">
            <div
              className="flex items-center gap-3 border-b px-4 py-3"
              style={{ background: `color-mix(in oklch, ${top.color} 8%, transparent)` }}
            >
              <label
                className="relative size-6 shrink-0 cursor-pointer overflow-hidden rounded-lg shadow-sm"
                style={{ background: top.color }}
              >
                <input
                  type="color"
                  value={top.color}
                  onChange={(e) => patch(top.id!, { color: e.target.value })}
                  className="absolute inset-0 cursor-pointer opacity-0"
                  aria-label={`Color of ${top.name}`}
                />
              </label>
              <InlineName
                value={top.name}
                onSave={(name) => patch(top.id!, { name })}
                className="font-semibold"
              />
              <Badge tone="outline" className="capitalize">
                {top.kind}
              </Badge>
              <div className="ml-auto flex items-center gap-2">
                {top.kind === "expense" && (
                  <Tooltip content="Essential (needs) vs. discretionary (wants)">
                    <label className="text-muted-foreground flex items-center gap-1.5 text-xs">
                      Essential
                      <Switch
                        checked={top.is_essential}
                        onCheckedChange={(v) => patch(top.id!, { is_essential: v })}
                      />
                    </label>
                  </Tooltip>
                )}
              </div>
            </div>
            <div className="divide-y">
              <CategoryRow
                c={top}
                isTop
                patch={patch}
                onMerge={() => setMerge(top)}
                onDelete={() => remove(top)}
              />
              {children.map((c) => (
                <CategoryRow
                  key={c.id}
                  c={c}
                  patch={patch}
                  onMerge={() => setMerge(c)}
                  onDelete={() => remove(c)}
                  tops={tree.map((t) => t.top)}
                />
              ))}
            </div>
            <button
              type="button"
              onClick={() => setAdding({ parent: top.id! })}
              className="text-muted-foreground hover:bg-muted/40 hover:text-foreground flex w-full items-center gap-2 border-t px-4 py-2 text-[13px]"
            >
              <Plus className="size-3.5" /> Add subcategory
            </button>
          </Card>
        ))}
      </div>
      <MergeDialog
        source={merge}
        categories={categories}
        onClose={() => setMerge(null)}
        onDone={invalidate}
      />
      <AddCategoryDialog state={adding} onClose={() => setAdding(null)} onDone={invalidate} />
    </div>
  );
}

function CategoryRow({
  c,
  isTop,
  patch,
  onMerge,
  onDelete,
  tops,
}: {
  c: Category;
  isTop?: boolean;
  patch: (id: number, body: Record<string, unknown>) => void;
  onMerge: () => void;
  onDelete: () => void;
  tops?: Category[];
}) {
  return (
    <div className="group flex items-center gap-2 px-4 py-1.5 text-sm">
      {isTop ? (
        <span className="text-muted-foreground flex-1 text-xs">
          Category budget (all subcategories)
        </span>
      ) : (
        <InlineName value={c.name} onSave={(name) => patch(c.id!, { name })} className="flex-1" />
      )}
      <span className="text-muted-foreground tabular text-xs">{c.transaction_count ?? 0} tx</span>
      <BudgetInput
        cents={c.monthly_budget_cents ?? null}
        onSave={(cents) => patch(c.id!, { set_budget: true, monthly_budget_cents: cents })}
      />
      <div className="flex gap-0.5 opacity-0 transition-opacity group-hover:opacity-100">
        {!isTop && tops && (
          <NativeSelect
            aria-label="Move to"
            className="h-7 w-28 text-xs"
            value={c.parent_id ?? ""}
            onChange={(e) => patch(c.id!, { set_parent: true, parent_id: Number(e.target.value) })}
          >
            {tops.map((t) => (
              <option key={t.id} value={t.id!}>
                {t.name}
              </option>
            ))}
          </NativeSelect>
        )}
        <Tooltip content="Merge into…">
          <Button variant="ghost" size="icon-sm" onClick={onMerge}>
            <GitMerge />
          </Button>
        </Tooltip>
        {!isTop && (
          <Tooltip content="Delete (only when unused)">
            <Button variant="danger-ghost" size="icon-sm" onClick={onDelete}>
              <Trash2 />
            </Button>
          </Tooltip>
        )}
      </div>
    </div>
  );
}

function InlineName({
  value,
  onSave,
  className,
}: {
  value: string;
  onSave: (v: string) => void;
  className?: string;
}) {
  const [v, setV] = useState(value);
  useEffect(() => setV(value), [value]);
  return (
    <input
      value={v}
      onChange={(e) => setV(e.target.value)}
      onBlur={() => v.trim() && v !== value && onSave(v.trim())}
      onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
      className={cn(
        "hover:border-border focus:border-ring focus:bg-card min-w-0 rounded-md border border-transparent bg-transparent px-1.5 py-0.5 outline-none",
        className,
      )}
      aria-label="Category name"
    />
  );
}

function BudgetInput({
  cents,
  onSave,
}: {
  cents: number | null;
  onSave: (cents: number | null) => void;
}) {
  const [v, setV] = useState(cents !== null ? String(cents / 100).replace(".", ",") : "");
  useEffect(() => setV(cents !== null ? String(cents / 100).replace(".", ",") : ""), [cents]);
  return (
    <div className="relative">
      <input
        value={v}
        placeholder="budget"
        onChange={(e) => setV(e.target.value)}
        onBlur={() => {
          const next = parseEurInput(v);
          if (next !== cents) onSave(next);
        }}
        onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
        className="bg-muted/60 tabular placeholder:text-muted-foreground/60 hover:border-border focus:border-ring focus:bg-card h-7 w-24 rounded-lg border border-transparent pr-9 pl-2 text-right text-xs outline-none"
        aria-label="Monthly budget"
      />
      <span className="text-muted-foreground pointer-events-none absolute top-1/2 right-2 -translate-y-1/2 text-[10px]">
        €/mo
      </span>
    </div>
  );
}

function MergeDialog({
  source,
  categories,
  onClose,
  onDone,
}: {
  source: Category | null;
  categories: Category[];
  onClose: () => void;
  onDone: () => void;
}) {
  const [target, setTarget] = useState<number | "">("");
  useEffect(() => setTarget(""), [source]);
  return (
    <Dialog open={!!source} onOpenChange={(o) => !o && onClose()}>
      <DialogContent
        title={`Merge “${source?.name}”`}
        description="All transactions, rules and subcategories move to the target. This can't be undone."
      >
        <NativeSelect
          value={target}
          onChange={(e) => setTarget(Number(e.target.value))}
          aria-label="Merge target"
        >
          <option value="">Choose target…</option>
          {categories
            .filter((c) => c.id !== source?.id && c.parent_id !== source?.id)
            .map((c) => (
              <option key={c.id} value={c.id!}>
                {c.path ?? c.name}
              </option>
            ))}
        </NativeSelect>
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant="danger"
            disabled={!target}
            onClick={async () => {
              const res = await unwrap(
                client.POST("/api/categories/merge", {
                  body: { source_id: source!.id!, target_id: Number(target) },
                }),
              );
              toast.success(
                `Merged; moved ${(res as { moved_transactions: number }).moved_transactions} transactions`,
              );
              onDone();
              onClose();
            }}
          >
            <GitMerge /> Merge
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

function AddCategoryDialog({
  state,
  onClose,
  onDone,
}: {
  state: { parent: number | null } | null;
  onClose: () => void;
  onDone: () => void;
}) {
  const [name, setName] = useState("");
  const [color, setColor] = useState("#6366f1");
  const [kind, setKind] = useState("expense");
  useEffect(() => setName(""), [state]);
  return (
    <Dialog open={!!state} onOpenChange={(o) => !o && onClose()}>
      <DialogContent title={state?.parent ? "New subcategory" : "New category"}>
        <Field label="Name">
          <Input value={name} onChange={(e) => setName(e.target.value)} autoFocus />
        </Field>
        {!state?.parent && (
          <div className="grid grid-cols-2 gap-3">
            <Field label="Kind">
              <NativeSelect value={kind} onChange={(e) => setKind(e.target.value)}>
                <option value="expense">Expense</option>
                <option value="income">Income</option>
                <option value="transfer">Transfer</option>
              </NativeSelect>
            </Field>
            <Field label="Color">
              <Input
                type="color"
                value={color}
                onChange={(e) => setColor(e.target.value)}
                className="p-1"
              />
            </Field>
          </div>
        )}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            disabled={!name.trim()}
            onClick={async () => {
              try {
                await unwrap(
                  client.POST("/api/categories", {
                    body: state?.parent
                      ? { name, parent_id: state.parent }
                      : { name, kind, color, parent_id: null },
                  }),
                );
                toast.success(`Added ${name}`);
                onDone();
                onClose();
              } catch (e) {
                toast.error((e as Error).message);
              }
            }}
          >
            Add
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

// --- Accounts ------------------------------------------------------------------------

function AccountsTab() {
  const { data: accounts = [] } = useAccounts();
  const { data: profiles = [] } = useProfiles();
  const invalidate = useInvalidateAll();
  async function patchAccount(id: number, body: Record<string, unknown>) {
    try {
      await unwrap(
        client.PATCH("/api/accounts/{account_id}", { params: { path: { account_id: id } }, body }),
      );
      invalidate();
    } catch (e) {
      toast.error((e as Error).message);
    }
  }
  return (
    <div className="grid gap-5">
      <Card>
        <CardHeader
          title="Accounts"
          description="Created during import. Match terms help detect transfers between your accounts."
        />
        <CardBody className="grid gap-2">
          {accounts.length === 0 && (
            <p className="text-muted-foreground text-sm">
              No accounts yet. Import a CSV to create one.
            </p>
          )}
          {accounts.map((a) => (
            <div
              key={a.id}
              className="grid items-center gap-3 rounded-xl border p-3 md:grid-cols-[1fr_140px_1.5fr_auto]"
            >
              <InlineName
                value={a.name}
                onSave={(name) => patchAccount(a.id, { name })}
                className="font-medium"
              />
              <NativeSelect
                value={a.type}
                onChange={(e) => patchAccount(a.id, { type: e.target.value })}
                className="h-8 text-[13px]"
              >
                <option value="checking">Checking</option>
                <option value="credit">Credit card</option>
                <option value="savings">Savings</option>
              </NativeSelect>
              <Input
                defaultValue={a.match_terms.join(", ")}
                placeholder="IBAN or names seen in other exports"
                className="h-8 text-[13px]"
                onBlur={(e) =>
                  patchAccount(a.id, {
                    match_terms: e.target.value
                      .split(",")
                      .map((x) => x.trim())
                      .filter(Boolean),
                  })
                }
              />
              <div className="flex items-center gap-2">
                <Badge>{a.transaction_count} tx</Badge>
                <Tooltip
                  content={a.transaction_count ? "Delete its imports first" : "Delete account"}
                >
                  <span>
                    <Button
                      variant="danger-ghost"
                      size="icon-sm"
                      disabled={a.transaction_count > 0}
                      onClick={async () => {
                        await unwrap(
                          client.DELETE("/api/accounts/{account_id}", {
                            params: { path: { account_id: a.id } },
                          }),
                        );
                        invalidate();
                      }}
                    >
                      <Trash2 />
                    </Button>
                  </span>
                </Tooltip>
              </div>
            </div>
          ))}
        </CardBody>
      </Card>
      <Card>
        <CardHeader
          title="Bank profiles"
          description="Saved column mappings, reused automatically when headers match."
        />
        <CardBody className="grid gap-2">
          {profiles.length === 0 && (
            <p className="text-muted-foreground text-sm">No profiles saved yet.</p>
          )}
          {profiles.map((p) => (
            <div
              key={p.id}
              className="flex flex-wrap items-center gap-3 rounded-xl border p-3 text-sm"
            >
              <span className="font-medium">{p.name}</span>
              <Badge tone="outline">“{p.delimiter === "\t" ? "tab" : p.delimiter}”</Badge>
              <Badge tone="outline">{p.date_format}</Badge>
              <Badge tone="outline">decimal {p.decimal_sep}</Badge>
              {p.invert_sign && <Badge tone="warning">inverted sign</Badge>}
              <span className="text-muted-foreground min-w-0 flex-1 truncate text-xs">
                {Object.entries(p.column_map)
                  .filter(([, v]) => v)
                  .map(([k, v]) => `${k}: ${v}`)
                  .join(" · ")}
              </span>
              <Button
                variant="danger-ghost"
                size="icon-sm"
                onClick={async () => {
                  await unwrap(
                    client.DELETE("/api/profiles/{profile_id}", {
                      params: { path: { profile_id: p.id } },
                    }),
                  );
                  invalidate();
                }}
              >
                <Trash2 />
              </Button>
            </div>
          ))}
        </CardBody>
      </Card>
    </div>
  );
}

// --- Data ----------------------------------------------------------------------------

function DataTab() {
  const input = useRef<HTMLInputElement>(null);
  const invalidate = useInvalidateAll();
  const [confirm, setConfirm] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <div className="grid gap-5 md:grid-cols-2">
      <Card>
        <CardHeader
          title="Export backup"
          description="Everything (transactions, rules, categories, preferences) as one JSON file."
        />
        <CardBody>
          <a href="/api/backup/export" download>
            <Button>
              <Download /> Download backup
            </Button>
          </a>
        </CardBody>
      </Card>
      <Card>
        <CardHeader
          title="Restore backup"
          description="Replaces all current data with the backup's contents."
        />
        <CardBody>
          <input
            ref={input}
            type="file"
            accept="application/json,.json"
            className="hidden"
            onChange={(e) => e.target.files?.[0] && setConfirm(e.target.files[0])}
          />
          <Button variant="outline" onClick={() => input.current?.click()}>
            <Upload /> Choose backup file…
          </Button>
        </CardBody>
      </Card>
      <Card className="md:col-span-2">
        <CardBody className="text-muted-foreground flex items-start gap-3 text-sm">
          <ShieldCheck className="text-success mt-0.5 size-5 shrink-0" />
          <p>
            Your data lives in a single SQLite file at{" "}
            <code className="bg-muted rounded px-1.5 py-0.5 text-xs">~/.cost-analyzer/data.db</code>
            . The app only listens on 127.0.0.1, makes no external network calls and sends no
            telemetry. Original CSV files are never modified; every import can be undone from the
            Import page.
          </p>
        </CardBody>
      </Card>
      <Dialog open={!!confirm} onOpenChange={(o) => !o && setConfirm(null)}>
        <DialogContent
          title="Replace all data?"
          description={`Restore from ${confirm?.name}. Current data will be overwritten.`}
        >
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setConfirm(null)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={busy}
              onClick={async () => {
                setBusy(true);
                const form = new FormData();
                form.append("file", confirm!);
                const res = await fetch("/api/backup/import", { method: "POST", body: form });
                setBusy(false);
                if (res.ok) {
                  const counts = (await res.json()) as Record<string, number>;
                  toast.success(`Restored ${counts.transactions ?? 0} transactions`);
                  invalidate();
                } else {
                  const body = await res.json().catch(() => ({}));
                  toast.error(body.detail ?? "Restore failed");
                }
                setConfirm(null);
                if (input.current) input.current.value = "";
              }}
            >
              Replace data
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}

// --- Local AI ------------------------------------------------------------------------

function AiTab() {
  const { data: prefs } = usePreferences();
  const save = useSavePreferences();
  const { data: status, refetch, isFetching } = useLlmStatus(true);
  const [model, setModel] = useState("");
  useEffect(() => {
    if (prefs) setModel(prefs.llm_model);
  }, [prefs]);
  if (!prefs) return null;
  return (
    <Card>
      <CardHeader
        title="Local LLM fallback (Ollama)"
        description="Optional and off by default. Only merchants that no rule matched are sent, to Ollama running on this machine. Suggestions always need your review."
        action={
          <Switch
            checked={prefs.llm_enabled}
            onCheckedChange={(v) =>
              save.mutate(
                { llm_enabled: v },
                { onSuccess: () => toast.success(v ? "Local AI enabled" : "Local AI disabled") },
              )
            }
            aria-label="Enable local AI"
          />
        }
      />
      <CardBody className="grid gap-4">
        <div className="grid gap-3 md:grid-cols-[1fr_auto] md:items-end">
          <Field
            label="Model"
            hint="e.g. qwen2.5:7b or llama3.1:8b (install with `ollama pull <model>`)"
          >
            <Input value={model} onChange={(e) => setModel(e.target.value)} />
          </Field>
          <Button
            variant="outline"
            onClick={() => save.mutate({ llm_model: model }, { onSuccess: () => refetch() })}
          >
            Save model
          </Button>
        </div>
        <div
          className={cn(
            "flex items-center gap-3 rounded-xl px-4 py-3 text-sm",
            status?.available ? "bg-success-soft" : "bg-muted",
          )}
        >
          <span
            className={cn(
              "size-2.5 rounded-full",
              status?.available ? "bg-success" : "bg-muted-foreground/50",
            )}
          />
          <span className="flex-1">
            {isFetching
              ? "Checking…"
              : status?.available
                ? status.model_installed
                  ? `Ollama is running and ${status.model} is installed.`
                  : `Ollama is running, but ${status.model} is not installed.`
                : `Ollama not reachable. ${status?.reason ?? ""} Rules keep working without it.`}
          </span>
          <Button size="sm" variant="ghost" onClick={() => refetch()}>
            Check again
          </Button>
        </div>
        {status?.models && status.models.length > 0 && (
          <p className="text-muted-foreground text-xs">Installed: {status.models.join(", ")}</p>
        )}
        <p className="text-muted-foreground text-xs">
          Requests time out after 10 seconds; the import continues without suggestions.
        </p>
      </CardBody>
    </Card>
  );
}
