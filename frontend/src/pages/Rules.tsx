import {
  ArrowDown,
  ArrowUp,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Sprout,
  Trash2,
  Wand2,
} from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { client, unwrap } from "@/api/client";
import { useInvalidateAll, useRules } from "@/api/hooks";
import { CategoryLabel, CategoryPicker } from "@/components/CategoryPicker";
import { EmptyState, PageBody, PageHeader } from "@/components/Layout";
import {
  Badge,
  Button,
  Card,
  ColorDot,
  Dialog,
  DialogContent,
  Field,
  Input,
  NativeSelect,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
  Tooltip,
} from "@/components/ui/primitives";
import { cn, eur, parseEurInput } from "@/lib/utils";

type RuleRow = NonNullable<ReturnType<typeof useRules>["data"]>[number];

interface Draft {
  id?: number;
  match_field: string;
  match_type: string;
  pattern: string;
  amount_min: string;
  amount_max: string;
  category_id: number | null;
}

const EMPTY: Draft = {
  match_field: "merchant",
  match_type: "contains",
  pattern: "",
  amount_min: "",
  amount_max: "",
  category_id: null,
};

export default function RulesPage() {
  const { data: rules = [], isLoading } = useRules("user");
  const { data: seed = [] } = useRules("seed");
  const invalidate = useInvalidateAll();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [rerunning, setRerunning] = useState(false);
  const [q, setQ] = useState("");

  async function move(index: number, delta: number) {
    const ids = rules.map((r) => r.id);
    const [moved] = ids.splice(index, 1);
    ids.splice(index + delta, 0, moved);
    await unwrap(client.POST("/api/rules/reorder", { body: { ids } }));
    invalidate();
  }

  async function remove(rule: RuleRow) {
    await unwrap(client.DELETE("/api/rules/{rule_id}", { params: { path: { rule_id: rule.id } } }));
    toast.success("Rule deleted");
    invalidate();
  }

  async function rerun() {
    setRerunning(true);
    try {
      const res = await unwrap(client.POST("/api/rules/recategorize"));
      toast.success(
        `Re-categorized: ${(res as { changed: number }).changed} transactions changed. Manual choices were kept.`,
      );
      invalidate();
    } finally {
      setRerunning(false);
    }
  }

  const seedFiltered = seed.filter(
    (r) =>
      !q ||
      r.description.toLowerCase().includes(q.toLowerCase()) ||
      r.category_path.toLowerCase().includes(q.toLowerCase()),
  );

  return (
    <>
      <PageHeader
        title="Rules"
        description="First match wins: transfers → your rules → learned merchants → built-in rules."
        actions={
          <>
            <Button variant="outline" size="sm" onClick={rerun} loading={rerunning}>
              <RefreshCw /> Re-run categorization
            </Button>
            <Button size="sm" onClick={() => setDraft(EMPTY)}>
              <Plus /> New rule
            </Button>
          </>
        }
      />
      <PageBody>
        <Tabs defaultValue="user">
          <TabsList className="mb-4">
            <TabsTrigger value="user">
              <Wand2 /> Your rules <Badge tone="primary">{rules.length}</Badge>
            </TabsTrigger>
            <TabsTrigger value="seed">
              <Sprout /> Built-in <Badge>{seed.length}</Badge>
            </TabsTrigger>
          </TabsList>
          <TabsContent value="user">
            {!isLoading && rules.length === 0 ? (
              <EmptyState
                icon={Wand2}
                title="No rules yet"
                description="Rules are created automatically when you correct a category, or you can add one yourself."
                action={
                  <Button onClick={() => setDraft(EMPTY)}>
                    <Plus /> New rule
                  </Button>
                }
              />
            ) : (
              <Card className="overflow-hidden">
                <table className="w-full text-sm">
                  <thead className="bg-muted/40 text-muted-foreground border-b text-left text-[11px] tracking-wide uppercase">
                    <tr>
                      <th className="w-16 px-4 py-2.5 font-medium">Order</th>
                      <th className="px-4 py-2.5 font-medium">When</th>
                      <th className="px-4 py-2.5 font-medium">Then</th>
                      <th className="px-4 py-2.5 font-medium">Origin</th>
                      <th className="px-4 py-2.5 text-right font-medium">Hits</th>
                      <th className="w-32 px-4 py-2.5" />
                    </tr>
                  </thead>
                  <tbody>
                    {rules.map((r, i) => (
                      <tr key={r.id} className="group hover:bg-muted/30 border-b last:border-0">
                        <td className="px-4 py-2">
                          <div className="flex items-center gap-0.5">
                            <span className="text-muted-foreground tabular w-5 text-xs">
                              {i + 1}
                            </span>
                            <Button
                              variant="ghost"
                              size="icon-sm"
                              disabled={i === 0}
                              onClick={() => move(i, -1)}
                              aria-label="Move up"
                            >
                              <ArrowUp />
                            </Button>
                            <Button
                              variant="ghost"
                              size="icon-sm"
                              disabled={i === rules.length - 1}
                              onClick={() => move(i, 1)}
                              aria-label="Move down"
                            >
                              <ArrowDown />
                            </Button>
                          </div>
                        </td>
                        <td className="px-4 py-2">
                          <RuleCondition rule={r} />
                        </td>
                        <td className="px-4 py-2">
                          <span className="inline-flex items-center gap-2">
                            <ColorDot color={r.category_color} /> {r.category_path}
                          </span>
                        </td>
                        <td className="px-4 py-2">
                          <Badge tone={r.created_from === "correction" ? "success" : "primary"}>
                            {r.created_from === "correction" ? "from correction" : "manual"}
                          </Badge>
                        </td>
                        <td className="tabular px-4 py-2 text-right">{r.hit_count}</td>
                        <td className="px-4 py-2">
                          <div className="flex justify-end gap-0.5 opacity-60 group-hover:opacity-100">
                            <Tooltip content="Edit">
                              <Button
                                variant="ghost"
                                size="icon-sm"
                                onClick={() =>
                                  setDraft({
                                    id: r.id,
                                    match_field: r.match_field,
                                    match_type: r.match_type,
                                    pattern: r.pattern,
                                    amount_min:
                                      r.amount_min !== null ? String(r.amount_min / 100) : "",
                                    amount_max:
                                      r.amount_max !== null ? String(r.amount_max / 100) : "",
                                    category_id: r.category_id,
                                  })
                                }
                              >
                                <Pencil />
                              </Button>
                            </Tooltip>
                            <Tooltip content="Delete">
                              <Button
                                variant="danger-ghost"
                                size="icon-sm"
                                onClick={() => remove(r)}
                              >
                                <Trash2 />
                              </Button>
                            </Tooltip>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Card>
            )}
          </TabsContent>
          <TabsContent value="seed">
            <div className="relative mb-3 max-w-xs">
              <Search className="text-muted-foreground pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2" />
              <Input
                value={q}
                onChange={(e) => setQ(e.target.value)}
                placeholder="Search built-in rules…"
                className="pl-9"
              />
            </div>
            <Card className="overflow-hidden">
              <div className="grid divide-y sm:grid-cols-2 sm:divide-y-0 lg:grid-cols-3">
                {seedFiltered.map((r) => (
                  <div key={r.id} className="flex items-center gap-3 border-b px-4 py-2 text-sm">
                    <span className="min-w-0 flex-1 truncate font-mono text-xs">
                      {r.description.replace(/^rule #\d+: any /, "")}
                    </span>
                    <span className="text-muted-foreground flex max-w-[50%] items-center gap-1.5 truncate text-xs">
                      <ColorDot color={r.category_color} />
                      {r.category_path}
                    </span>
                    {r.hit_count > 0 && <Badge tone="primary">{r.hit_count}</Badge>}
                  </div>
                ))}
              </div>
            </Card>
          </TabsContent>
        </Tabs>
      </PageBody>
      <RuleDialog draft={draft} onClose={() => setDraft(null)} onSaved={invalidate} />
    </>
  );
}

function RuleCondition({ rule }: { rule: RuleRow }) {
  const field = rule.match_field === "any" ? "any text" : rule.match_field;
  const range =
    rule.amount_min !== null || rule.amount_max !== null
      ? ` and amount ${rule.amount_min !== null ? `≥ ${eur(rule.amount_min)}` : ""}${
          rule.amount_min !== null && rule.amount_max !== null ? " and " : ""
        }${rule.amount_max !== null ? `≤ ${eur(rule.amount_max)}` : ""}`
      : "";
  return (
    <span className="text-[13px]">
      <span className="text-muted-foreground">{field}</span>{" "}
      {rule.match_type !== "amount_range" && (
        <>
          <span className="text-muted-foreground">{rule.match_type}</span>{" "}
          <code className="bg-muted rounded-md px-1.5 py-0.5 font-mono text-xs">
            {rule.pattern}
          </code>
        </>
      )}
      {rule.match_type === "amount_range" && rule.pattern && (
        <>
          <span className="text-muted-foreground">contains</span>{" "}
          <code className="bg-muted rounded-md px-1.5 py-0.5 font-mono text-xs">
            {rule.pattern}
          </code>
        </>
      )}
      <span className="text-muted-foreground">{range}</span>
    </span>
  );
}

function RuleDialog({
  draft,
  onClose,
  onSaved,
}: {
  draft: Draft | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [d, setD] = useState<Draft>(EMPTY);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (draft) setD(draft);
  }, [draft]);
  async function save() {
    if (d.category_id === null) {
      toast.error("Pick a category");
      return;
    }
    setBusy(true);
    const body = {
      match_field: d.match_field,
      match_type: d.match_type,
      pattern: d.pattern.trim(),
      amount_min: parseEurInput(d.amount_min),
      amount_max: parseEurInput(d.amount_max),
      category_id: d.category_id,
    };
    try {
      if (d.id) {
        await unwrap(
          client.PATCH("/api/rules/{rule_id}", { params: { path: { rule_id: d.id } }, body }),
        );
      } else {
        await unwrap(client.POST("/api/rules", { body }));
      }
      toast.success("Rule saved. Re-run categorization to apply it to existing transactions.");
      onSaved();
      onClose();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog open={!!draft} onOpenChange={(o) => !o && onClose()}>
      <DialogContent
        title={d.id ? "Edit rule" : "New rule"}
        description="Amounts are signed: expenses are negative (e.g. −200 to −50)."
      >
        <div className="grid grid-cols-2 gap-3">
          <Field label="Field">
            <NativeSelect
              value={d.match_field}
              onChange={(e) => setD({ ...d, match_field: e.target.value })}
            >
              <option value="merchant">Merchant</option>
              <option value="counterparty">Counterparty</option>
              <option value="description">Description</option>
              <option value="any">Any text</option>
            </NativeSelect>
          </Field>
          <Field label="Match">
            <NativeSelect
              value={d.match_type}
              onChange={(e) => setD({ ...d, match_type: e.target.value })}
            >
              <option value="contains">contains</option>
              <option value="equals">equals</option>
              <option value="regex">regex</option>
              <option value="amount_range">amount range</option>
            </NativeSelect>
          </Field>
          <Field
            label={d.match_type === "amount_range" ? "Text (optional)" : "Pattern"}
            className="col-span-2"
          >
            <Input
              value={d.pattern}
              onChange={(e) => setD({ ...d, pattern: e.target.value })}
              placeholder={d.match_type === "regex" ? "^(WOLT|FOODORA)" : "WOLT"}
              className={cn(d.match_type === "regex" && "font-mono")}
              autoFocus
            />
          </Field>
          <Field label="Amount from (€)">
            <Input
              value={d.amount_min}
              onChange={(e) => setD({ ...d, amount_min: e.target.value })}
              placeholder="−200"
            />
          </Field>
          <Field label="Amount to (€)">
            <Input
              value={d.amount_max}
              onChange={(e) => setD({ ...d, amount_max: e.target.value })}
              placeholder="−50"
            />
          </Field>
          <Field label="Category" className="col-span-2">
            <CategoryPicker
              value={d.category_id}
              allowNone={false}
              placeholder="Choose category…"
              onChange={(id) => setD({ ...d, category_id: id })}
              className="border-input bg-card h-9 w-full"
            />
          </Field>
        </div>
        {d.category_id !== null && (
          <p className="text-muted-foreground text-xs">
            Preview: transactions where {d.match_field} {d.match_type} “{d.pattern}” →{" "}
            <CategoryLabel id={d.category_id} />
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={save} loading={busy}>
            Save rule
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
