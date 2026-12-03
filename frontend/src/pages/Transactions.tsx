import {
  flexRender,
  getCoreRowModel,
  useReactTable,
  type ColumnDef,
  type RowSelectionState,
} from "@tanstack/react-table";
import {
  ArrowDown,
  ArrowLeftRight,
  ArrowUp,
  ChevronLeft,
  ChevronRight,
  EyeOff,
  Info,
  Search,
  StickyNote,
  Tags,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { client, unwrap } from "@/api/client";
import {
  useAccounts,
  useBulkUpdate,
  useCategoryOptions,
  useTransactions,
  useUpdateTransaction,
} from "@/api/hooks";
import type { SearchRequest, Transaction } from "@/api/types";
import { CategoryPicker } from "@/components/CategoryPicker";
import { EmptyState, PageBody, PageHeader } from "@/components/Layout";
import {
  Badge,
  Button,
  Card,
  Checkbox,
  Dialog,
  DialogContent,
  Input,
  NativeSelect,
  Popover,
  PopoverContent,
  PopoverTrigger,
  Segmented,
  Skeleton,
  Tooltip,
} from "@/components/ui/primitives";
import { cn, eur, formatDate, formatMonth, pluralize } from "@/lib/utils";

const PAGE_SIZE = 50;

const SOURCE_LABEL: Record<
  string,
  { label: string; tone: "primary" | "success" | "warning" | "neutral" | "outline" }
> = {
  manual: { label: "manual", tone: "success" },
  rule: { label: "rule", tone: "primary" },
  learned: { label: "learned", tone: "primary" },
  llm: { label: "AI", tone: "warning" },
  none: { label: "—", tone: "outline" },
};

function useSearchState() {
  const [params, setParams] = useSearchParams();
  const location = useLocation();
  const state = location.state as { ids?: number[]; title?: string } | null;
  const list = (key: string) => (params.get(key) ?? "").split(",").filter(Boolean).map(Number);
  const body: SearchRequest = {
    q: params.get("q") ?? "",
    month: params.get("month"),
    date_from: params.get("from"),
    date_to: params.get("to"),
    account_ids: list("accounts"),
    category_ids: list("category"),
    exclude_category_ids: list("exclude"),
    uncategorized: params.get("uncategorized") === "1",
    merchant: params.get("merchant"),
    flow: params.get("flow") ?? "all",
    essential: params.get("essential") ?? "all",
    include_transfers: params.get("analysis") !== "1" && params.get("transfers") !== "0",
    include_excluded: params.get("analysis") !== "1",
    only_transfers: params.get("transfers") === "only",
    ids: state?.ids ?? [],
    sort: params.get("sort") ?? "booked_on",
    desc: params.get("dir") !== "asc",
    offset: Number(params.get("page") ?? 0) * PAGE_SIZE,
    limit: PAGE_SIZE,
  };
  const update = (patch: Record<string, string | null>, keepPage = false) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) {
      if (v === null || v === "") next.delete(k);
      else next.set(k, v);
    }
    if (!keepPage) next.delete("page");
    setParams(next, { state: location.state, replace: true });
  };
  return {
    body,
    params,
    update,
    idsTitle: state?.ids ? (state.title ?? "Selected transactions") : null,
  };
}

export default function TransactionsPage() {
  const { body, params, update, idsTitle } = useSearchState();
  const navigate = useNavigate();
  const { data, isLoading, isFetching } = useTransactions(body);
  const { data: accounts = [] } = useAccounts();
  const { data: options = [] } = useCategoryOptions();
  const updateTx = useUpdateTransaction();
  const bulk = useBulkUpdate();
  const [search, setSearch] = useState(body.q ?? "");
  const [selection, setSelection] = useState<RowSelectionState>({});
  const [applyPrompt, setApplyPrompt] = useState<{
    tx: Transaction;
    categoryId: number | null;
    count: number;
  } | null>(null);
  const [noteFor, setNoteFor] = useState<Transaction | null>(null);

  useEffect(() => {
    const t = setTimeout(() => {
      if (search !== (body.q ?? "")) update({ q: search });
    }, 250);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [search]);

  useEffect(() => setSelection({}), [data?.rows]);

  const rows = useMemo(() => data?.rows ?? [], [data]);
  const page = Number(params.get("page") ?? 0);
  const pages = Math.max(1, Math.ceil((data?.total ?? 0) / PAGE_SIZE));

  async function changeCategory(tx: Transaction, categoryId: number | null) {
    if (categoryId === tx.category_id) return;
    let count = 1;
    if (tx.merchant_normalized && categoryId !== null) {
      const res = await unwrap(
        client.GET("/api/transactions/merchant-count", {
          params: { query: { merchant: tx.merchant_normalized } },
        }),
      );
      count = (res as { count: number }).count;
    }
    if (count > 1) {
      setApplyPrompt({ tx, categoryId, count });
      return;
    }
    updateTx.mutate(
      { id: tx.id, category_id: categoryId, set_category: true, create_rule: categoryId !== null },
      { onSuccess: () => toast.success("Category updated") },
    );
  }

  // Rebuilt every render (50 rows) so cell callbacks always see the current filters.
  const columns: ColumnDef<Transaction>[] = [
    {
      id: "select",
      size: 36,
      header: ({ table }) => (
        <Checkbox
          aria-label="Select all"
          checked={
            table.getIsAllRowsSelected()
              ? true
              : table.getIsSomeRowsSelected()
                ? "indeterminate"
                : false
          }
          onCheckedChange={(v) => table.toggleAllRowsSelected(!!v)}
        />
      ),
      cell: ({ row }) => (
        <Checkbox
          aria-label="Select row"
          checked={row.getIsSelected()}
          onCheckedChange={(v) => row.toggleSelected(!!v)}
        />
      ),
    },
    {
      id: "booked_on",
      header: "Date",
      size: 96,
      cell: ({ row }) => (
        <span className="text-muted-foreground tabular">{formatDate(row.original.booked_on)}</span>
      ),
    },
    {
      id: "merchant",
      header: "Merchant",
      cell: ({ row }) => {
        const t = row.original;
        return (
          <div className="min-w-0 py-0.5">
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                className="hover:text-primary truncate font-medium capitalize"
                onClick={() => update({ merchant: t.merchant_normalized })}
                title="Show all from this merchant"
              >
                {(t.merchant_normalized || t.counterparty_raw || "—").toLowerCase()}
              </button>
              {t.is_transfer && (
                <Badge tone="neutral">
                  <ArrowLeftRight className="size-3" /> transfer
                </Badge>
              )}
              {t.is_excluded && (
                <Badge tone="warning">
                  <EyeOff className="size-3" /> excluded
                </Badge>
              )}
              {t.note && (
                <Tooltip content={t.note}>
                  <StickyNote className="text-warning size-3.5" />
                </Tooltip>
              )}
            </div>
            <div className="text-muted-foreground truncate text-xs">
              {[t.description, accounts.length > 1 ? t.account_name : null]
                .filter(Boolean)
                .join(" · ") || t.counterparty_raw}
            </div>
          </div>
        );
      },
    },
    {
      id: "category",
      header: "Category",
      size: 260,
      cell: ({ row }) => {
        const t = row.original;
        const src = SOURCE_LABEL[t.category_source] ?? SOURCE_LABEL.none;
        return (
          <div className="flex min-w-0 items-center gap-1">
            <CategoryPicker
              value={t.category_id}
              onChange={(id) => void changeCategory(t, id)}
              className="min-w-0 flex-1"
            />
            <Tooltip
              content={
                t.category_detail
                  ? `${t.category_detail}${t.category_source !== "manual" ? ` · ${Math.round(t.confidence * 100)}% confidence` : ""}`
                  : null
              }
            >
              <span>
                <Badge tone={src.tone}>{src.label}</Badge>
              </span>
            </Tooltip>
          </div>
        );
      },
    },
    {
      id: "amount_cents",
      header: () => <div className="text-right">Amount</div>,
      size: 120,
      cell: ({ row }) => (
        <div
          className={cn(
            "tabular text-right font-semibold",
            row.original.amount_cents > 0 && "text-success",
            (row.original.is_transfer || row.original.is_excluded) &&
              "text-muted-foreground font-normal",
          )}
        >
          {eur(row.original.amount_cents, { sign: true })}
        </div>
      ),
    },
    {
      id: "actions",
      size: 72,
      cell: ({ row }) => {
        const t = row.original;
        return (
          <div className="flex justify-end gap-0.5 opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100">
            <Tooltip content="Add a note">
              <Button
                variant="ghost"
                size="icon-sm"
                onClick={() => setNoteFor(t)}
                aria-label="Note"
              >
                <StickyNote />
              </Button>
            </Tooltip>
            <Tooltip
              content={t.is_excluded ? "Include in analysis" : "Exclude from analysis (one-off)"}
            >
              <Button
                variant="ghost"
                size="icon-sm"
                aria-label="Toggle exclude"
                onClick={() => updateTx.mutate({ id: t.id, is_excluded: !t.is_excluded })}
              >
                <EyeOff className={cn(t.is_excluded && "text-warning")} />
              </Button>
            </Tooltip>
          </div>
        );
      },
    },
  ];

  const table = useReactTable({
    data: rows,
    columns,
    getCoreRowModel: getCoreRowModel(),
    getRowId: (r) => String(r.id),
    state: { rowSelection: selection },
    onRowSelectionChange: setSelection,
    enableRowSelection: true,
  });
  const selectedIds = Object.keys(selection)
    .filter((k) => selection[k])
    .map(Number);

  const chips: { key: string; label: string; clear: Record<string, string | null> }[] = [];
  if (params.get("month"))
    chips.push({
      key: "month",
      label: formatMonth(params.get("month")!, true),
      clear: { month: null },
    });
  if (params.get("from") || params.get("to"))
    chips.push({
      key: "range",
      label: `${formatDate(params.get("from")) === "–" ? "…" : formatDate(params.get("from"))} – ${formatDate(params.get("to")) === "–" ? "today" : formatDate(params.get("to"))}`,
      clear: { from: null, to: null },
    });
  if (body.category_ids?.length)
    chips.push({
      key: "category",
      label: body.category_ids.map((id) => options.find((o) => o.id === id)?.path ?? id).join(", "),
      clear: { category: null },
    });
  if (body.exclude_category_ids?.length)
    chips.push({
      key: "exclude",
      label: `${body.exclude_category_ids.length} categories hidden`,
      clear: { exclude: null },
    });
  if (params.get("merchant"))
    chips.push({ key: "merchant", label: params.get("merchant")!, clear: { merchant: null } });
  if (params.get("essential"))
    chips.push({ key: "essential", label: params.get("essential")!, clear: { essential: null } });
  if (params.get("accounts"))
    chips.push({
      key: "accounts",
      label: body
        .account_ids!.map((id) => accounts.find((a) => a.id === id)?.name ?? id)
        .join(", "),
      clear: { accounts: null },
    });
  if (params.get("analysis"))
    chips.push({ key: "analysis", label: "Counted in analysis only", clear: { analysis: null } });

  return (
    <>
      <PageHeader
        title={idsTitle ?? "Transactions"}
        description={
          data
            ? `${pluralize(data.total, "transaction")} · net ${eur(data.sum_cents, { sign: true })}`
            : "Search, filter and fix categories"
        }
        actions={
          idsTitle && (
            <Button
              variant="outline"
              size="sm"
              onClick={() => navigate("/transactions", { replace: true })}
            >
              <X /> Show all
            </Button>
          )
        }
      >
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <div className="relative w-full max-w-xs">
            <Search className="text-muted-foreground pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2" />
            <Input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search merchant, text, note…"
              className="h-8 pl-9 text-[13px]"
            />
          </div>
          <Segmented
            value={(body.flow as "all" | "income" | "expense") ?? "all"}
            onChange={(flow) => update({ flow: flow === "all" ? null : flow })}
            options={[
              { value: "all", label: "All" },
              { value: "expense", label: "Expenses" },
              { value: "income", label: "Income" },
            ]}
          />
          <Popover>
            <PopoverTrigger asChild>
              <Button variant="outline" size="sm">
                <Tags /> Category
              </Button>
            </PopoverTrigger>
            <PopoverContent className="w-72 p-1.5">
              <div className="mb-1 flex gap-1 p-1">
                <Button
                  size="sm"
                  variant={body.uncategorized ? "default" : "secondary"}
                  className="flex-1"
                  onClick={() =>
                    update({ uncategorized: body.uncategorized ? null : "1", category: null })
                  }
                >
                  Uncategorized only
                </Button>
              </div>
              <div className="max-h-72 scrollbar-thin overflow-y-auto">
                {options
                  .filter((o) => o.id === o.top_id)
                  .map((o) => (
                    <button
                      key={o.id}
                      type="button"
                      className="hover:bg-muted flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-sm"
                      onClick={() => update({ category: String(o.id), uncategorized: null })}
                    >
                      <span className="size-2.5 rounded-full" style={{ background: o.color }} />
                      {o.name}
                    </button>
                  ))}
              </div>
            </PopoverContent>
          </Popover>
          {accounts.length > 1 && (
            <NativeSelect
              aria-label="Account"
              className="h-8 w-44 text-[13px]"
              value={params.get("accounts") ?? ""}
              onChange={(e) => update({ accounts: e.target.value || null })}
            >
              <option value="">All accounts</option>
              {accounts.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </NativeSelect>
          )}
          <NativeSelect
            aria-label="Transfers"
            className="h-8 w-44 text-[13px]"
            value={params.get("transfers") ?? ""}
            onChange={(e) => update({ transfers: e.target.value || null })}
          >
            <option value="">With transfers</option>
            <option value="0">Without transfers</option>
            <option value="only">Transfers only</option>
          </NativeSelect>
        </div>
        {chips.length > 0 && (
          <div className="mt-3 flex flex-wrap items-center gap-1.5">
            {chips.map((c) => (
              <button
                key={c.key}
                type="button"
                onClick={() => update(c.clear)}
                className="bg-primary-soft text-primary inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-medium hover:opacity-80"
              >
                {c.label}
                <X className="size-3" />
              </button>
            ))}
            <button
              type="button"
              onClick={() => navigate("/transactions", { replace: true })}
              className="text-muted-foreground hover:text-foreground text-xs"
            >
              Clear all
            </button>
          </div>
        )}
      </PageHeader>
      <PageBody>
        {selectedIds.length > 0 && (
          <div className="bg-card animate-in sticky top-[150px] z-20 mb-3 flex flex-wrap items-center gap-3 rounded-2xl border px-4 py-2.5 shadow-[var(--shadow-pop)]">
            <span className="text-sm font-medium">
              {pluralize(selectedIds.length, "transaction")} selected
            </span>
            <CategoryPicker
              value={null}
              placeholder="Set category…"
              onChange={(id) =>
                bulk.mutate(
                  { ids: selectedIds, category_id: id, set_category: true },
                  {
                    onSuccess: () =>
                      toast.success(`Recategorized ${selectedIds.length} transactions`),
                  },
                )
              }
              className="border-border bg-muted"
            />
            <Button
              variant="outline"
              size="sm"
              onClick={() => bulk.mutate({ ids: selectedIds, is_excluded: true })}
            >
              <EyeOff /> Exclude
            </Button>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => bulk.mutate({ ids: selectedIds, is_excluded: false })}
            >
              Include
            </Button>
            <Button variant="ghost" size="sm" className="ml-auto" onClick={() => setSelection({})}>
              Clear
            </Button>
          </div>
        )}
        {isLoading ? (
          <Skeleton className="h-[600px] rounded-2xl" />
        ) : rows.length === 0 ? (
          <EmptyState
            icon={Search}
            title="No transactions match"
            description="Try a different search or clear some filters."
          />
        ) : (
          <Card className={cn("overflow-hidden transition-opacity", isFetching && "opacity-70")}>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[760px] table-fixed text-sm">
                <colgroup>
                  {table.getAllLeafColumns().map((c) => (
                    <col
                      key={c.id}
                      style={{ width: c.id === "merchant" ? undefined : c.getSize() }}
                    />
                  ))}
                </colgroup>
                <thead className="bg-muted/40 text-muted-foreground border-b text-left text-[11px] tracking-wide uppercase">
                  {table.getHeaderGroups().map((hg) => (
                    <tr key={hg.id}>
                      {hg.headers.map((h) => {
                        const sortable = ["booked_on", "amount_cents", "merchant"].includes(h.id);
                        const active = body.sort === h.id;
                        return (
                          <th key={h.id} className="px-3 py-2.5 font-medium">
                            {sortable ? (
                              <button
                                type="button"
                                className={cn(
                                  "hover:text-foreground inline-flex items-center gap-1 uppercase",
                                  h.id === "amount_cents" && "ml-auto flex",
                                  active && "text-foreground",
                                )}
                                onClick={() =>
                                  update({ sort: h.id, dir: active && body.desc ? "asc" : null })
                                }
                              >
                                {flexRender(h.column.columnDef.header, h.getContext())}
                                {active &&
                                  (body.desc ? (
                                    <ArrowDown className="size-3" />
                                  ) : (
                                    <ArrowUp className="size-3" />
                                  ))}
                              </button>
                            ) : (
                              flexRender(h.column.columnDef.header, h.getContext())
                            )}
                          </th>
                        );
                      })}
                    </tr>
                  ))}
                </thead>
                <tbody>
                  {table.getRowModel().rows.map((row) => (
                    <tr
                      key={row.id}
                      className={cn(
                        "group border-border/60 hover:bg-muted/40 border-b transition-colors last:border-0",
                        row.getIsSelected() && "bg-primary-soft/50",
                        row.original.is_excluded && "opacity-60",
                      )}
                    >
                      {row.getVisibleCells().map((cell) => (
                        <td key={cell.id} className="px-3 py-1.5 align-middle">
                          {flexRender(cell.column.columnDef.cell, cell.getContext())}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="text-muted-foreground flex items-center justify-between border-t px-4 py-2.5 text-xs">
              <span>
                {body.offset! + 1}–{Math.min(body.offset! + PAGE_SIZE, data!.total)} of{" "}
                {data!.total.toLocaleString("fi-FI")}
              </span>
              <div className="flex items-center gap-1">
                <Button
                  variant="ghost"
                  size="icon-sm"
                  disabled={page === 0}
                  onClick={() => update({ page: String(page - 1) }, true)}
                  aria-label="Previous page"
                >
                  <ChevronLeft />
                </Button>
                <span className="tabular px-2">
                  {page + 1} / {pages}
                </span>
                <Button
                  variant="ghost"
                  size="icon-sm"
                  disabled={page + 1 >= pages}
                  onClick={() => update({ page: String(page + 1) }, true)}
                  aria-label="Next page"
                >
                  <ChevronRight />
                </Button>
              </div>
            </div>
          </Card>
        )}
      </PageBody>

      <ApplyToAllDialog
        prompt={applyPrompt}
        onClose={() => setApplyPrompt(null)}
        onConfirm={(applyAll, createRule) => {
          if (!applyPrompt) return;
          updateTx.mutate(
            {
              id: applyPrompt.tx.id,
              category_id: applyPrompt.categoryId,
              set_category: true,
              apply_to_merchant: applyAll,
              create_rule: createRule,
            },
            {
              onSuccess: (res) => {
                const r = res as { affected: number; rule_created: boolean };
                toast.success(
                  `Updated ${pluralize(r.affected, "transaction")}${r.rule_created ? " and saved a rule" : ""}`,
                );
              },
            },
          );
          setApplyPrompt(null);
        }}
      />
      <NoteDialog
        tx={noteFor}
        onClose={() => setNoteFor(null)}
        onSave={(note) => {
          if (noteFor) updateTx.mutate({ id: noteFor.id, note });
          setNoteFor(null);
        }}
      />
    </>
  );
}

function ApplyToAllDialog({
  prompt,
  onClose,
  onConfirm,
}: {
  prompt: { tx: Transaction; categoryId: number | null; count: number } | null;
  onClose: () => void;
  onConfirm: (applyAll: boolean, createRule: boolean) => void;
}) {
  const [applyAll, setApplyAll] = useState(true);
  const [createRule, setCreateRule] = useState(true);
  const { data: options = [] } = useCategoryOptions();
  useEffect(() => {
    setApplyAll(true);
    setCreateRule(true);
  }, [prompt]);
  const cat = options.find((o) => o.id === prompt?.categoryId);
  const merchant = prompt?.tx.merchant_normalized ?? "";
  return (
    <Dialog open={!!prompt} onOpenChange={(o) => !o && onClose()}>
      <DialogContent
        title="Apply this change more widely?"
        description={
          <>
            Moving to <b className="text-foreground">{cat?.path ?? "Uncategorized"}</b>.
          </>
        }
      >
        <div className="grid gap-3">
          <label className="hover:bg-muted/50 flex cursor-pointer items-start gap-3 rounded-xl border p-3">
            <Checkbox
              checked={applyAll}
              onCheckedChange={(v) => setApplyAll(!!v)}
              className="mt-0.5"
            />
            <span>
              <span className="text-sm font-medium">
                Apply to all {prompt?.count} transactions from {merchant}
              </span>
              <span className="text-muted-foreground block text-xs">
                Marks them as manually categorized; they'll never be overwritten.
              </span>
            </span>
          </label>
          <label className="hover:bg-muted/50 flex cursor-pointer items-start gap-3 rounded-xl border p-3">
            <Checkbox
              checked={createRule}
              onCheckedChange={(v) => setCreateRule(!!v)}
              className="mt-0.5"
            />
            <span>
              <span className="text-sm font-medium">Create a rule for future imports</span>
              <span className="text-muted-foreground block text-xs">
                merchant equals “{merchant}” → {cat?.path}
              </span>
            </span>
          </label>
        </div>
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={() => onConfirm(applyAll, createRule)} autoFocus>
            Apply
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

function NoteDialog({
  tx,
  onClose,
  onSave,
}: {
  tx: Transaction | null;
  onClose: () => void;
  onSave: (note: string) => void;
}) {
  const [note, setNote] = useState("");
  useEffect(() => setNote(tx?.note ?? ""), [tx]);
  return (
    <Dialog open={!!tx} onOpenChange={(o) => !o && onClose()}>
      <DialogContent
        title="Note"
        description={
          tx && (
            <>
              {tx.merchant_normalized} · {formatDate(tx.booked_on)} · {eur(tx.amount_cents)}
            </>
          )
        }
      >
        <textarea
          value={note}
          onChange={(e) => setNote(e.target.value)}
          rows={4}
          autoFocus
          className="border-input bg-card focus-visible:border-ring focus-visible:ring-ring/20 w-full rounded-xl border p-3 text-sm outline-none focus-visible:ring-3"
          placeholder="e.g. Birthday present for Anna"
        />
        <div className="flex items-center justify-between">
          <span className="text-muted-foreground flex items-center gap-1 text-xs">
            <Info className="size-3.5" /> Notes are searchable.
          </span>
          <div className="flex gap-2">
            <Button variant="ghost" onClick={onClose}>
              Cancel
            </Button>
            <Button onClick={() => onSave(note)}>Save note</Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
