import { useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowRight,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  FileSpreadsheet,
  FileUp,
  History,
  Layers,
  Sparkles,
  Split,
  Trash2,
  Undo2,
  UploadCloud,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { client, unwrap } from "@/api/client";
import { useAccounts, useBatches, useCategoryOptions } from "@/api/hooks";
import type {
  CommitResult,
  FileAnalysis,
  PreviewResult,
  ProfileSpec,
  ReviewGroup,
  ReviewPayload,
} from "@/api/types";
import { CategoryCommand, CategoryPicker } from "@/components/CategoryPicker";
import { PageBody, PageHeader } from "@/components/Layout";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  Checkbox,
  Field,
  Input,
  Kbd,
  LinkButton,
  NativeSelect,
  Popover,
  PopoverAnchor,
  PopoverContent,
  Progress,
  Segmented,
  Switch,
  Tooltip,
} from "@/components/ui/primitives";
import { cn, eur, formatDate, pluralize } from "@/lib/utils";

type Step = "upload" | "mapping" | "review" | "done";
const MAX_BYTES = 20 * 1024 * 1024;

export default function ImportPage() {
  const [queue, setQueue] = useState<FileAnalysis[]>([]);
  const [index, setIndex] = useState(0);
  const [step, setStep] = useState<Step>("upload");
  const [review, setReview] = useState<ReviewPayload | null>(null);
  const [results, setResults] = useState<(CommitResult & { filename: string })[]>([]);
  const qc = useQueryClient();
  const current = queue[index];

  const nextFile = (result?: CommitResult & { filename: string }) => {
    const all = result ? [...results, result] : results;
    setResults(all);
    setReview(null);
    if (index + 1 < queue.length) {
      setIndex(index + 1);
      setStep("mapping");
    } else {
      setStep("done");
      qc.invalidateQueries();
    }
  };

  const reset = () => {
    setQueue([]);
    setIndex(0);
    setResults([]);
    setReview(null);
    setStep("upload");
  };

  return (
    <>
      <PageHeader
        title="Import"
        description="Bring in CSV exports from any bank. Nothing is saved until you commit."
        actions={
          step !== "upload" && step !== "done" ? (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                queue.forEach((f) =>
                  client.DELETE("/api/imports/files/{token}", {
                    params: { path: { token: f.token } },
                  }),
                );
                reset();
              }}
            >
              <X /> Cancel import
            </Button>
          ) : null
        }
      >
        <Stepper step={step} file={current} index={index} total={queue.length} />
      </PageHeader>
      <PageBody className="max-w-[1200px]">
        {step === "upload" && (
          <UploadStep
            onUploaded={(files) => {
              setQueue(files);
              setIndex(0);
              setResults([]);
              setStep("mapping");
            }}
          />
        )}
        {step === "mapping" && current && (
          <MappingStep
            key={current.token}
            file={current}
            onSkip={() => nextFile()}
            onStaged={(payload) => {
              setReview(payload);
              setStep("review");
            }}
          />
        )}
        {step === "review" && review && (
          <ReviewStep
            key={review.token}
            review={review}
            onBack={() => setStep("mapping")}
            onCommitted={(res) => nextFile({ ...res, filename: review.filename })}
          />
        )}
        {step === "done" && <DoneStep results={results} onAgain={reset} />}
        {step === "upload" && <ImportHistory />}
      </PageBody>
    </>
  );
}

function Stepper({
  step,
  file,
  index,
  total,
}: {
  step: Step;
  file?: FileAnalysis;
  index: number;
  total: number;
}) {
  const steps: { id: Step; label: string }[] = [
    { id: "upload", label: "Upload" },
    { id: "mapping", label: "Map columns" },
    { id: "review", label: "Review categories" },
    { id: "done", label: "Done" },
  ];
  const at = steps.findIndex((s) => s.id === step);
  return (
    <div className="mt-4 flex flex-wrap items-center gap-2">
      {steps.map((s, i) => (
        <div key={s.id} className="flex items-center gap-2">
          <div
            className={cn(
              "flex items-center gap-2 rounded-full py-1 pr-3 pl-1 text-[13px] font-medium",
              i === at
                ? "bg-primary-soft text-primary"
                : i < at
                  ? "text-foreground"
                  : "text-muted-foreground",
            )}
          >
            <span
              className={cn(
                "grid size-5 place-items-center rounded-full text-[11px]",
                i < at ? "bg-success text-white" : i === at ? "bg-primary text-white" : "bg-muted",
              )}
            >
              {i < at ? <Check className="size-3" strokeWidth={3} /> : i + 1}
            </span>
            {s.label}
          </div>
          {i < steps.length - 1 && <ChevronRight className="text-muted-foreground/50 size-4" />}
        </div>
      ))}
      {file && total > 1 && step !== "done" && (
        <Badge tone="outline" className="ml-auto">
          File {index + 1} of {total}: {file.filename}
        </Badge>
      )}
    </div>
  );
}

// --- Step 1: upload ------------------------------------------------------------------

function UploadStep({ onUploaded }: { onUploaded: (files: FileAnalysis[]) => void }) {
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<{ filename: string; error: string }[]>([]);
  const input = useRef<HTMLInputElement>(null);

  async function upload(list: FileList | File[]) {
    const files = Array.from(list);
    if (!files.length) return;
    const tooBig = files.filter((f) => f.size > MAX_BYTES);
    const ok = files.filter((f) => f.size <= MAX_BYTES);
    const errs = tooBig.map((f) => ({
      filename: f.name,
      error: `${f.name} is larger than 20 MB.`,
    }));
    if (!ok.length) {
      setErrors(errs);
      return;
    }
    setBusy(true);
    const form = new FormData();
    ok.forEach((f) => form.append("files", f));
    try {
      const res = await fetch("/api/imports/files", { method: "POST", body: form });
      if (!res.ok) throw new Error(`Upload failed (${res.status})`);
      const data = (await res.json()) as FileAnalysis[];
      const good = data.filter((d) => !d.error);
      setErrors([
        ...errs,
        ...data.filter((d) => d.error).map((d) => ({ filename: d.filename, error: d.error! })),
      ]);
      if (good.length) onUploaded(good);
    } catch (e) {
      toast.error((e as Error).message || "Can't reach the local server.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-5">
      <label
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          void upload(e.dataTransfer.files);
        }}
        className={cn(
          "group bg-card relative flex cursor-pointer flex-col items-center justify-center overflow-hidden rounded-3xl border-2 border-dashed px-6 py-16 text-center transition-all",
          dragging
            ? "border-primary bg-primary-soft/40 scale-[1.01]"
            : "hover:border-primary/50 hover:bg-muted/30",
        )}
      >
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_50%_0%,color-mix(in_oklch,var(--color-primary)_10%,transparent),transparent_60%)]" />
        <div className="relative mb-5 grid size-16 place-items-center rounded-2xl bg-gradient-to-br from-indigo-500 to-violet-500 text-white shadow-lg shadow-indigo-500/30 transition-transform group-hover:-translate-y-1">
          <UploadCloud className="size-8" />
        </div>
        <h2 className="relative text-lg font-semibold">
          {busy ? "Reading your files…" : "Drop CSV exports here"}
        </h2>
        <p className="text-muted-foreground relative mt-1 max-w-md text-sm">
          or click to choose files. Any bank works: encoding, delimiter, header row and number
          format are detected automatically. Max 20 MB per file.
        </p>
        <input
          ref={input}
          type="file"
          accept=".csv,.txt,.tsv,text/csv"
          multiple
          className="sr-only"
          data-testid="file-input"
          onChange={(e) => e.target.files && void upload(e.target.files)}
        />
        <div className="text-muted-foreground relative mt-6 flex flex-wrap justify-center gap-2 text-xs">
          {["UTF-8 / Windows-1252", "; , tab", "1 234,56 · 1,234.56", "dd.mm.yyyy · ISO"].map(
            (t) => (
              <span key={t} className="bg-card rounded-full border px-2.5 py-1">
                {t}
              </span>
            ),
          )}
        </div>
      </label>
      {errors.map((e) => (
        <div
          key={e.filename + e.error}
          className="border-danger/30 bg-danger-soft flex items-start gap-3 rounded-2xl border px-4 py-3 text-sm"
        >
          <AlertTriangle className="text-danger mt-0.5 size-4 shrink-0" />
          <div>
            <div className="font-medium">{e.filename}</div>
            <div className="text-muted-foreground">{e.error}</div>
          </div>
        </div>
      ))}
    </div>
  );
}

// --- Step 2: mapping wizard ----------------------------------------------------------

const FIELD_LABELS: Record<string, { label: string; hint: string; required?: boolean }> = {
  date: { label: "Date", hint: "Booking date", required: true },
  amount: { label: "Amount", hint: "Signed amount (or use debit + credit)" },
  debit: { label: "Debit", hint: "Money out, if in its own column" },
  credit: { label: "Credit", hint: "Money in, if in its own column" },
  counterparty: { label: "Counterparty", hint: "Payee / merchant" },
  payer: { label: "Payer", hint: "Used for money in, if separate" },
  description: { label: "Description", hint: "Message / purpose" },
  reference: { label: "Reference", hint: "Archive ID / reference" },
  currency: { label: "Currency", hint: "Optional" },
  balance: { label: "Balance", hint: "Optional" },
};

const DATE_FORMATS = [
  ["%d.%m.%Y", "31.12.2026"],
  ["%d.%m.%y", "31.12.26"],
  ["%Y-%m-%d", "2026-12-31"],
  ["%Y/%m/%d", "2026/12/31"],
  ["%d/%m/%Y", "31/12/2026"],
  ["%m/%d/%Y", "12/31/2026"],
  ["%Y.%m.%d", "2026.12.31"],
  ["%d-%m-%Y", "31-12-2026"],
  ["%Y%m%d", "20261231"],
];

function MappingStep({
  file,
  onStaged,
  onSkip,
}: {
  file: FileAnalysis;
  onStaged: (r: ReviewPayload) => void;
  onSkip: () => void;
}) {
  const { data: accounts = [], isSuccess: accountsLoaded } = useAccounts();
  const [spec, setSpec] = useState<ProfileSpec>(file.suggested_spec);
  const [preview, setPreview] = useState<PreviewResult | null>(null);
  const [accountChoice, setAccountChoice] = useState<string>("");
  const [newAccount, setNewAccount] = useState({
    name: "",
    type: "checking",
    iban: file.account_hint ?? "",
  });
  const [saveProfile, setSaveProfile] = useState(!file.matched_profile);
  const [profileName, setProfileName] = useState("");
  const [busy, setBusy] = useState(false);
  const [showMapping, setShowMapping] = useState(!file.matched_profile);

  useEffect(() => {
    // Wait for the account list: defaulting to "new" while it loads would try to
    // create a duplicate account on every later import.
    if (accountChoice || !accountsLoaded) return;
    setAccountChoice(accounts.length ? String(accounts[0].id) : "new");
  }, [accounts, accountsLoaded, accountChoice]);

  useEffect(() => {
    const t = setTimeout(async () => {
      try {
        const res = await unwrap(
          client.POST("/api/imports/files/{token}/preview", {
            params: { path: { token: file.token } },
            body: spec,
          }),
        );
        setPreview(res as unknown as PreviewResult);
      } catch (e) {
        toast.error((e as Error).message);
      }
    }, 200);
    return () => clearTimeout(t);
  }, [spec, file.token]);

  const headers = preview?.headers ?? file.headers;
  const cmap = spec.column_map ?? {};
  const setField = (field: string, header: string) =>
    setSpec({ ...spec, column_map: { ...cmap, [field]: header || null } });

  async function stage() {
    setBusy(true);
    try {
      const res = await unwrap(
        client.POST("/api/imports/files/{token}/stage", {
          params: { path: { token: file.token } },
          body: {
            spec,
            account_id: accountChoice !== "new" ? Number(accountChoice) : null,
            new_account:
              accountChoice === "new"
                ? {
                    name: newAccount.name || "Main account",
                    type: newAccount.type,
                    iban: newAccount.iban,
                    match_terms: [],
                  }
                : null,
            save_profile_name: saveProfile ? profileName || defaultProfileName(file) : null,
          },
        }),
      );
      onStaged(res as unknown as ReviewPayload);
    } catch (e) {
      toast.error((e as Error).message, { duration: 8000 });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_340px]">
      <div className="grid min-w-0 gap-5">
        <Card>
          <CardHeader
            title={
              <span className="flex items-center gap-2">
                <FileSpreadsheet className="text-primary size-4" /> {file.filename}
              </span>
            }
            description={`${pluralize(file.row_count, "row")} · ${file.encoding} · delimiter “${
              file.delimiter === "\t" ? "tab" : file.delimiter
            }” · header on line ${file.skip_rows + 1}`}
            action={
              file.matched_profile ? (
                <Badge tone="success">
                  <Check className="size-3" /> Profile “{file.matched_profile.name}”
                </Badge>
              ) : (
                <Badge tone="warning">New format</Badge>
              )
            }
          />
          <CardBody>
            {file.previously_imported && (
              <div className="bg-warning-soft mb-4 flex items-center gap-2 rounded-xl px-3 py-2 text-sm">
                <History className="text-warning size-4" />
                This exact file was imported before. Duplicates will be skipped automatically.
              </div>
            )}
            {file.matched_profile && !showMapping ? (
              <div className="bg-muted/50 flex items-center justify-between rounded-xl px-4 py-3 text-sm">
                <span>Columns were recognized from your saved bank profile.</span>
                <Button variant="link" size="sm" onClick={() => setShowMapping(true)}>
                  Adjust mapping
                </Button>
              </div>
            ) : (
              <div className="grid gap-5">
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5">
                  {Object.entries(FIELD_LABELS).map(([field, meta]) => (
                    <Field
                      key={field}
                      label={
                        <>
                          {meta.label}
                          {meta.required && <span className="text-danger"> *</span>}
                        </>
                      }
                    >
                      <NativeSelect
                        aria-label={`Column for ${meta.label}`}
                        value={(cmap[field] as string | null) ?? ""}
                        onChange={(e) => setField(field, e.target.value)}
                        className={cn(
                          "h-8 text-[13px]",
                          cmap[field] && "border-primary/40 bg-primary-soft/30",
                        )}
                      >
                        <option value="">—</option>
                        {headers.map((h) => (
                          <option key={h} value={h}>
                            {h}
                          </option>
                        ))}
                      </NativeSelect>
                    </Field>
                  ))}
                </div>
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <Field label="Date format">
                    <NativeSelect
                      value={spec.date_format ?? ""}
                      onChange={(e) => setSpec({ ...spec, date_format: e.target.value })}
                      className="h-8 text-[13px]"
                    >
                      {DATE_FORMATS.map(([f, ex]) => (
                        <option key={f} value={f}>
                          {ex}
                        </option>
                      ))}
                    </NativeSelect>
                  </Field>
                  <Field label="Decimal separator">
                    <Segmented
                      value={(spec.decimal_sep ?? ",") as "," | "."}
                      onChange={(v) => setSpec({ ...spec, decimal_sep: v })}
                      options={[
                        { value: ",", label: "1 234,56" },
                        { value: ".", label: "1,234.56" },
                      ]}
                    />
                  </Field>
                  <Field label="Header row (line)">
                    <Input
                      type="number"
                      min={1}
                      value={(spec.skip_rows ?? 0) + 1}
                      onChange={(e) =>
                        setSpec({ ...spec, skip_rows: Math.max(0, Number(e.target.value) - 1) })
                      }
                      className="h-8 text-[13px]"
                    />
                  </Field>
                  <Field label="Purchases are positive" hint="Credit card statements">
                    <div className="flex h-8 items-center">
                      <Switch
                        checked={!!spec.invert_sign}
                        onCheckedChange={(v) => setSpec({ ...spec, invert_sign: v })}
                        aria-label="Invert sign"
                      />
                    </div>
                  </Field>
                </div>
              </div>
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader
            title="Live preview"
            description={
              preview
                ? preview.ok
                  ? `${pluralize(preview.total_rows, "transaction")} · total ${eur(preview.sum_cents, { sign: true })}${
                      preview.skipped_summary
                        ? ` · ${preview.skipped_summary} summary rows skipped`
                        : ""
                    }`
                  : "Fix the mapping to continue"
                : "Parsing…"
            }
            action={
              preview?.ok ? (
                <Badge tone="success">
                  <Check className="size-3" /> Looks good
                </Badge>
              ) : null
            }
          />
          <CardBody className="pt-3">
            {preview && preview.errors.length > 0 && (
              <div className="border-danger/30 bg-danger-soft mb-3 rounded-xl border px-4 py-3 text-sm">
                <div className="mb-1 flex items-center gap-2 font-medium">
                  <AlertTriangle className="text-danger size-4" />
                  {preview.error_count && preview.error_count > preview.errors.length
                    ? `${preview.error_count} rows can't be read`
                    : "Some rows can't be read"}
                </div>
                <ul className="text-muted-foreground list-disc pl-6">
                  {preview.errors.slice(0, 4).map((e) => (
                    <li key={e}>{e}</li>
                  ))}
                </ul>
              </div>
            )}
            <div className="scrollbar-thin overflow-x-auto rounded-xl border">
              <table className="w-full text-[13px]">
                <thead className="bg-muted/50 text-muted-foreground text-left text-[11px] tracking-wide uppercase">
                  <tr>
                    <th className="px-3 py-2 font-medium">Date</th>
                    <th className="px-3 py-2 font-medium">Merchant</th>
                    <th className="px-3 py-2 font-medium">Description</th>
                    <th className="px-3 py-2 text-right font-medium">Amount</th>
                  </tr>
                </thead>
                <tbody>
                  {(preview?.rows ?? []).map((r) => (
                    <tr key={r.row} className="border-t">
                      <td className="tabular px-3 py-1.5 whitespace-nowrap">
                        {formatDate(r.booked_on)}
                      </td>
                      <td className="max-w-[220px] truncate px-3 py-1.5 font-medium">
                        {r.merchant}
                        {r.counterparty && r.counterparty.toUpperCase() !== r.merchant && (
                          <span className="text-muted-foreground ml-1.5 text-xs font-normal">
                            {r.counterparty}
                          </span>
                        )}
                      </td>
                      <td className="text-muted-foreground max-w-[260px] truncate px-3 py-1.5">
                        {r.description}
                      </td>
                      <td
                        className={cn(
                          "tabular px-3 py-1.5 text-right font-medium whitespace-nowrap",
                          r.amount_cents > 0 && "text-success",
                        )}
                      >
                        {eur(r.amount_cents, { sign: true })}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {!showMapping && null}
            <details className="text-muted-foreground mt-3 text-xs">
              <summary className="hover:text-foreground cursor-pointer select-none">
                Raw file rows
              </summary>
              <div className="mt-2 scrollbar-thin overflow-x-auto rounded-xl border">
                <table className="w-full font-mono text-[11px]">
                  <thead className="bg-muted/50">
                    <tr>
                      {file.headers.map((h) => (
                        <th key={h} className="px-2 py-1 text-left whitespace-nowrap">
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {file.sample_rows.map((r, i) => (
                      <tr key={i} className="border-t">
                        {r.map((c, j) => (
                          <td
                            key={j}
                            className="max-w-[200px] truncate px-2 py-1 whitespace-nowrap"
                          >
                            {c}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          </CardBody>
        </Card>
      </div>

      <div className="grid content-start gap-5 lg:sticky lg:top-[170px]">
        <Card>
          <CardHeader title="Account" description="Which account is this export from?" />
          <CardBody className="grid gap-3">
            <NativeSelect
              aria-label="Account"
              value={accountChoice}
              onChange={(e) => setAccountChoice(e.target.value)}
            >
              {accounts.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name} ({a.type})
                </option>
              ))}
              <option value="new">+ New account…</option>
            </NativeSelect>
            {accountChoice === "new" && (
              <div className="bg-muted/50 grid gap-3 rounded-xl p-3">
                <Field label="Name">
                  <Input
                    value={newAccount.name}
                    onChange={(e) => setNewAccount({ ...newAccount, name: e.target.value })}
                    placeholder="e.g. OP checking"
                    aria-label="New account name"
                  />
                </Field>
                <Field label="Type">
                  <Segmented
                    value={newAccount.type as "checking" | "credit" | "savings"}
                    onChange={(type) => {
                      setNewAccount({ ...newAccount, type });
                      if (type === "credit") setSpec({ ...spec, invert_sign: spec.invert_sign });
                    }}
                    options={[
                      { value: "checking", label: "Checking" },
                      { value: "credit", label: "Credit" },
                      { value: "savings", label: "Savings" },
                    ]}
                  />
                </Field>
                <Field
                  label="IBAN (optional)"
                  hint="Used to detect transfers between your accounts"
                >
                  <Input
                    value={newAccount.iban}
                    onChange={(e) => setNewAccount({ ...newAccount, iban: e.target.value })}
                    placeholder="FI12 3456 …"
                  />
                </Field>
              </div>
            )}
          </CardBody>
        </Card>
        {!file.matched_profile && (
          <Card>
            <CardBody className="grid gap-3">
              <label className="flex items-center justify-between gap-3">
                <span>
                  <span className="text-sm font-medium">Save as bank profile</span>
                  <span className="text-muted-foreground block text-xs">
                    Next time this format is recognized automatically.
                  </span>
                </span>
                <Switch checked={saveProfile} onCheckedChange={setSaveProfile} />
              </label>
              {saveProfile && (
                <Input
                  value={profileName}
                  onChange={(e) => setProfileName(e.target.value)}
                  placeholder={defaultProfileName(file)}
                  aria-label="Profile name"
                />
              )}
            </CardBody>
          </Card>
        )}
        <Button
          size="lg"
          onClick={stage}
          loading={busy}
          disabled={!preview?.ok || !accountChoice}
          data-testid="continue-review"
        >
          Continue to review <ArrowRight />
        </Button>
        <Button variant="ghost" size="sm" onClick={onSkip}>
          Skip this file
        </Button>
      </div>
    </div>
  );
}

function defaultProfileName(file: FileAnalysis) {
  return (
    file.filename.replace(/\.(csv|txt|tsv)$/i, "").replace(/[_-]?\d{4}[_-]?\d{2}.*$/, "") ||
    "My bank"
  );
}

// --- Step 3: review ------------------------------------------------------------------

interface GroupState {
  category: number | null;
  changed: boolean;
  createRule: boolean;
  confirmed: boolean;
  split: boolean;
  rows: Record<number, number | null>; // per-row overrides when split
}

function ReviewStep({
  review,
  onBack,
  onCommitted,
}: {
  review: ReviewPayload;
  onBack: () => void;
  onCommitted: (r: CommitResult) => void;
}) {
  const { data: options = [] } = useCategoryOptions();
  const [state, setState] = useState<Record<string, GroupState>>(() =>
    Object.fromEntries(
      review.groups.map((g) => [
        g.merchant,
        {
          category: g.category_id,
          changed: false,
          createRule: true,
          confirmed: false,
          split: false,
          rows: {},
        },
      ]),
    ),
  );
  const [active, setActive] = useState(0);
  const [pickerFor, setPickerFor] = useState<{ merchant: string; search: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [filter, setFilter] = useState<"all" | "review">("all");
  const listRef = useRef<HTMLDivElement>(null);

  const groups = useMemo(
    () =>
      filter === "review"
        ? review.groups.filter(
            (g) => g.needs_review && !state[g.merchant].changed && !state[g.merchant].confirmed,
          )
        : review.groups,
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [filter, review.groups],
  );

  const categorizedRows = review.groups.reduce((sum, g) => {
    const s = state[g.merchant];
    if (s.split)
      return sum + g.transactions.filter((t) => (s.rows[t.row] ?? s.category) !== null).length;
    return sum + (s.category !== null ? g.count : 0);
  }, 0);
  const needReview = review.groups
    .filter((g) => g.needs_review && !state[g.merchant].changed && !state[g.merchant].confirmed)
    .reduce((s, g) => s + g.count, 0);

  const setGroup = useCallback((merchant: string, patch: Partial<GroupState>) => {
    setState((prev) => ({ ...prev, [merchant]: { ...prev[merchant], ...patch } }));
  }, []);

  const pick = (g: ReviewGroup, id: number | null) => {
    setGroup(g.merchant, { category: id, changed: id !== g.category_id, confirmed: true });
    setPickerFor(null);
    setActive((a) => Math.min(a + 1, groups.length - 1));
  };

  const acceptHighConfidence = useCallback(() => {
    let n = 0;
    setState((prev) => {
      const next = { ...prev };
      for (const g of review.groups) {
        if (g.category_id !== null && g.confidence > 0.9 && !prev[g.merchant].changed) {
          next[g.merchant] = { ...prev[g.merchant], confirmed: true };
          n++;
        }
      }
      return next;
    });
    toast.success(`Accepted all suggestions above 90% confidence`);
    return n;
  }, [review.groups]);

  // Keyboard-first review: arrows move, typing searches categories, Enter confirms, A accepts.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (pickerFor) return;
      const target = e.target as HTMLElement;
      if (["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)) return;
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      const g = groups[active];
      if (e.key === "ArrowDown") {
        e.preventDefault();
        setActive((a) => Math.min(a + 1, groups.length - 1));
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        setActive((a) => Math.max(a - 1, 0));
      } else if (e.key === "Enter" && g) {
        e.preventDefault();
        setGroup(g.merchant, { confirmed: true });
        setActive((a) => Math.min(a + 1, groups.length - 1));
      } else if (e.key === "A") {
        e.preventDefault();
        acceptHighConfidence();
      } else if (e.key === "S" && g) {
        e.preventDefault();
        setGroup(g.merchant, { split: !state[g.merchant].split });
      } else if (e.key.length === 1 && /\S/.test(e.key) && g) {
        e.preventDefault();
        setPickerFor({ merchant: g.merchant, search: e.key });
      } else if (e.key === " " && g) {
        e.preventDefault();
        setPickerFor({ merchant: g.merchant, search: "" });
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [groups, active, pickerFor, state, setGroup, acceptHighConfidence]);

  useEffect(() => {
    listRef.current
      ?.querySelector(`[data-index="${active}"]`)
      ?.scrollIntoView({ block: "nearest" });
  }, [active]);

  async function commit() {
    setBusy(true);
    const assignments: Record<string, number | null> = {};
    const create_rules: { merchant: string; category_id: number }[] = [];
    for (const g of review.groups) {
      const s = state[g.merchant];
      for (const t of g.transactions) {
        const final = s.split
          ? s.rows[t.row] !== undefined
            ? s.rows[t.row]
            : s.category
          : s.category;
        const differsFromSuggestion = final !== t.category_id;
        if (differsFromSuggestion || (s.changed && !s.split)) assignments[String(t.row)] = final;
      }
      if (
        s.changed &&
        s.createRule &&
        s.category !== null &&
        !s.split &&
        g.merchant !== "(no merchant)"
      ) {
        create_rules.push({ merchant: g.merchant, category_id: s.category });
      }
    }
    try {
      const res = await unwrap(
        client.POST("/api/imports/files/{token}/commit", {
          params: { path: { token: review.token } },
          body: { assignments, create_rules },
        }),
      );
      onCommitted(res as unknown as CommitResult);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const share = review.rows_new ? categorizedRows / review.rows_new : 1;

  return (
    <div className="grid gap-5">
      <Card className="overflow-hidden">
        <div className="grid gap-4 p-5 md:grid-cols-[1fr_auto] md:items-center">
          <div>
            <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
              <h2 className="text-lg font-semibold tracking-tight" data-testid="review-progress">
                {pluralize(review.rows_new, "row")}, {categorizedRows} categorized, {needReview}{" "}
                need review
              </h2>
              {review.rows_duplicate > 0 && (
                <Badge tone="neutral">
                  <Layers className="size-3" /> {review.rows_duplicate} duplicates skipped
                </Badge>
              )}
              {review.skipped_summary > 0 && (
                <Badge tone="neutral">{review.skipped_summary} summary rows ignored</Badge>
              )}
            </div>
            <p className="text-muted-foreground mt-1 text-sm">
              {formatDate(review.date_from)} – {formatDate(review.date_to)} · grouped by merchant,
              fix one group to fix all its rows. You can commit with items still uncategorized.
            </p>
            <Progress value={share} className="mt-3 h-2" />
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="ghost" onClick={onBack}>
              Back
            </Button>
            <Button variant="outline" onClick={acceptHighConfidence}>
              <Sparkles /> Accept ≥ 90% <Kbd>⇧A</Kbd>
            </Button>
            <Button onClick={commit} loading={busy} size="lg" data-testid="commit-import">
              Commit {pluralize(review.rows_new, "transaction")}
            </Button>
          </div>
        </div>
        <div className="bg-muted/30 text-muted-foreground flex flex-wrap items-center justify-between gap-3 border-t px-5 py-2.5 text-xs">
          <div className="flex flex-wrap items-center gap-3">
            <span className="flex items-center gap-1">
              <Kbd>↑</Kbd>
              <Kbd>↓</Kbd> move
            </span>
            <span className="flex items-center gap-1">
              <Kbd>type</Kbd> search category
            </span>
            <span className="flex items-center gap-1">
              <Kbd>↵</Kbd> confirm
            </span>
            <span className="flex items-center gap-1">
              <Kbd>⇧S</Kbd> split
            </span>
            <span className="flex items-center gap-1">
              <Kbd>⇧A</Kbd> accept all ≥ 90%
            </span>
          </div>
          <Segmented
            value={filter}
            onChange={(f) => {
              setFilter(f);
              setActive(0);
            }}
            options={[
              { value: "all", label: `All ${review.groups.length}` },
              { value: "review", label: "Needs review" },
            ]}
          />
        </div>
      </Card>

      {review.rows_new === 0 ? (
        <Card className="p-10 text-center">
          <CheckCircle2 className="text-success mx-auto mb-3 size-10" />
          <h3 className="font-semibold">Everything in this file is already imported</h3>
          <p className="text-muted-foreground text-sm">
            All {review.rows_duplicate} rows were found in your data. Committing records the import
            but adds nothing.
          </p>
        </Card>
      ) : (
        <Card className="overflow-hidden">
          <div ref={listRef} className="divide-y">
            {groups.map((g, i) => {
              const s = state[g.merchant];
              const isActive = i === active;
              const current = options.find((o) => o.id === s.category);
              return (
                <div
                  key={g.merchant}
                  data-index={i}
                  onClick={() => setActive(i)}
                  className={cn(
                    "relative transition-colors",
                    isActive ? "bg-primary-soft/40" : "hover:bg-muted/30",
                  )}
                >
                  {isActive && (
                    <span className="bg-primary absolute inset-y-0 left-0 w-1 rounded-r" />
                  )}
                  <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-3 px-5 py-3 md:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_auto_auto]">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="truncate font-medium">{g.merchant}</span>
                        <Badge tone="outline">{g.count}×</Badge>
                        {g.is_transfer && <Badge>transfer</Badge>}
                      </div>
                      <div className="text-muted-foreground truncate text-xs">
                        {g.transactions[0]?.description || g.transactions[0]?.counterparty}
                      </div>
                    </div>
                    <div className="hidden min-w-0 items-center gap-2 md:flex">
                      <Popover
                        open={pickerFor?.merchant === g.merchant}
                        onOpenChange={(o) =>
                          setPickerFor(o ? { merchant: g.merchant, search: "" } : null)
                        }
                      >
                        <PopoverAnchor asChild>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              setActive(i);
                              setPickerFor({ merchant: g.merchant, search: "" });
                            }}
                            className={cn(
                              "bg-card hover:border-primary/40 flex h-9 w-full min-w-0 items-center gap-2 rounded-xl border px-3 text-left text-sm shadow-xs transition-colors",
                              !current && "text-muted-foreground border-dashed",
                              s.changed && "border-primary/50",
                            )}
                            data-testid={`category-${g.merchant}`}
                          >
                            <span
                              className="size-2.5 shrink-0 rounded-full"
                              style={{ background: current?.color ?? "var(--color-border)" }}
                            />
                            <span className="truncate">{current?.path ?? "Choose category…"}</span>
                            <ChevronDown className="ml-auto size-3.5 shrink-0 opacity-50" />
                          </button>
                        </PopoverAnchor>
                        <PopoverContent
                          className="w-80 p-1.5"
                          onOpenAutoFocus={(e) => e.preventDefault()}
                        >
                          <CategoryCommand
                            value={s.category}
                            initialSearch={pickerFor?.search ?? ""}
                            onSelect={(id) => pick(g, id)}
                          />
                        </PopoverContent>
                      </Popover>
                    </div>
                    <div className="flex items-center gap-2">
                      <ConfidenceBadge group={g} state={s} />
                    </div>
                    <div className="flex items-center justify-end gap-1">
                      <span
                        className={cn(
                          "tabular w-24 text-right font-semibold",
                          g.total_cents > 0 && "text-success",
                        )}
                      >
                        {eur(g.total_cents, { sign: true })}
                      </span>
                      <Tooltip content={s.split ? "Merge rows" : "Split into rows (⇧S)"}>
                        <Button
                          variant="ghost"
                          size="icon-sm"
                          aria-label="Split group"
                          onClick={(e) => {
                            e.stopPropagation();
                            setGroup(g.merchant, { split: !s.split });
                          }}
                        >
                          <Split className={cn(s.split && "text-primary")} />
                        </Button>
                      </Tooltip>
                    </div>
                  </div>
                  <div className="px-5 pb-3 md:hidden">
                    <CategoryPicker
                      value={s.category}
                      onChange={(id) => pick(g, id)}
                      className="border-border bg-card w-full"
                    />
                  </div>
                  {s.changed && !s.split && g.merchant !== "(no merchant)" && (
                    <div className="text-muted-foreground flex items-center gap-2 px-5 pb-3 text-xs">
                      <Checkbox
                        id={`rule-${g.merchant}`}
                        checked={s.createRule}
                        onCheckedChange={(v) => setGroup(g.merchant, { createRule: !!v })}
                      />
                      <label htmlFor={`rule-${g.merchant}`} className="cursor-pointer">
                        Create a rule for future imports: merchant equals “{g.merchant}”
                      </label>
                    </div>
                  )}
                  {s.split && (
                    <div className="bg-card mx-5 mb-3 overflow-hidden rounded-xl border">
                      {g.transactions.map((t) => (
                        <div
                          key={t.row}
                          className="flex items-center gap-3 border-b px-3 py-1.5 text-[13px] last:border-0"
                        >
                          <span className="text-muted-foreground tabular w-20">
                            {formatDate(t.booked_on)}
                          </span>
                          <span className="text-muted-foreground min-w-0 flex-1 truncate">
                            {t.description || t.counterparty}
                          </span>
                          <CategoryPicker
                            value={s.rows[t.row] !== undefined ? s.rows[t.row] : s.category}
                            onChange={(id) =>
                              setGroup(g.merchant, { rows: { ...s.rows, [t.row]: id } })
                            }
                            className="w-56"
                          />
                          <span className="tabular w-24 text-right font-medium">
                            {eur(t.amount_cents, { sign: true })}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
            {groups.length === 0 && (
              <div className="text-muted-foreground p-10 text-center text-sm">
                <CheckCircle2 className="text-success mx-auto mb-2 size-8" />
                Nothing left to review.
              </div>
            )}
          </div>
        </Card>
      )}
    </div>
  );
}

function ConfidenceBadge({ group, state }: { group: ReviewGroup; state: GroupState }) {
  if (state.changed)
    return (
      <Badge tone="success">
        <Check className="size-3" /> set by you
      </Badge>
    );
  if (state.confirmed && state.category !== null)
    return (
      <Badge tone="success">
        <Check className="size-3" /> confirmed
      </Badge>
    );
  if (group.category_id === null) return <Badge tone="warning">needs category</Badge>;
  const pct = Math.round(group.confidence * 100);
  return (
    <Tooltip content={group.detail}>
      <span>
        <Badge tone={group.source === "llm" ? "warning" : pct >= 90 ? "primary" : "warning"}>
          {group.source === "llm" ? <Sparkles className="size-3" /> : null}
          {group.source === "learned" ? "learned" : group.source === "llm" ? "AI" : "rule"} · {pct}%
        </Badge>
      </span>
    </Tooltip>
  );
}

// --- Step 4: done --------------------------------------------------------------------

function DoneStep({
  results,
  onAgain,
}: {
  results: (CommitResult & { filename: string })[];
  onAgain: () => void;
}) {
  const added = results.reduce((s, r) => s + r.rows_new, 0);
  const dupes = results.reduce((s, r) => s + r.rows_duplicate, 0);
  const rules = results.reduce((s, r) => s + r.rules_created, 0);
  return (
    <Card className="mx-auto max-w-xl overflow-hidden text-center">
      <div className="from-success-soft bg-gradient-to-b to-transparent px-6 pt-10 pb-6">
        <div className="bg-success shadow-success/30 mx-auto mb-4 grid size-14 place-items-center rounded-full text-white shadow-lg">
          <Check className="size-7" strokeWidth={3} />
        </div>
        <h2 className="text-xl font-semibold" data-testid="import-done">
          {results.length ? "Import complete" : "Nothing imported"}
        </h2>
        <p className="text-muted-foreground mt-1 text-sm">
          {pluralize(added, "new transaction")} added
          {dupes ? `, ${pluralize(dupes, "duplicate")} skipped` : ""}
          {rules ? `, ${pluralize(rules, "rule")} learned` : ""}.
        </p>
      </div>
      <div className="grid gap-2 px-6 pb-6">
        {results.map((r) => (
          <div
            key={r.batch_id}
            className="bg-muted/50 flex items-center gap-3 rounded-xl px-3 py-2 text-left text-sm"
          >
            <FileUp className="text-muted-foreground size-4" />
            <span className="flex-1 truncate">{r.filename}</span>
            <span className="text-muted-foreground">+{r.rows_new}</span>
          </div>
        ))}
        <div className="mt-3 flex justify-center gap-2">
          <Button variant="outline" onClick={onAgain}>
            Import more
          </Button>
          <LinkButton to="/">
            Open dashboard <ArrowRight />
          </LinkButton>
        </div>
      </div>
    </Card>
  );
}

// --- History -------------------------------------------------------------------------

function ImportHistory() {
  const { data: batches = [] } = useBatches();
  const qc = useQueryClient();
  const [confirm, setConfirm] = useState<number | null>(null);
  if (!batches.length) return null;
  return (
    <Card className="mt-6">
      <CardHeader
        title="Previous imports"
        description="Deleting an import removes exactly the transactions it added. Your original files are never touched."
      />
      <CardBody className="px-2 pt-3">
        <div className="divide-y">
          {batches.map((b) => (
            <div key={b.id} className="flex flex-wrap items-center gap-3 px-3 py-2.5 text-sm">
              <FileSpreadsheet className="text-muted-foreground size-4" />
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium">{b.filename}</div>
                <div className="text-muted-foreground text-xs">
                  {b.account_name} · {formatDate(b.date_from)} – {formatDate(b.date_to)} · imported{" "}
                  {formatDate(b.imported_at)}
                </div>
              </div>
              <Badge tone="success">+{b.rows_new}</Badge>
              {b.rows_duplicate > 0 && <Badge>{b.rows_duplicate} dup</Badge>}
              {confirm === b.id ? (
                <div className="flex items-center gap-1">
                  <Button
                    size="sm"
                    variant="danger"
                    onClick={async () => {
                      const res = await unwrap(
                        client.DELETE("/api/imports/batches/{batch_id}", {
                          params: { path: { batch_id: b.id } },
                        }),
                      );
                      toast.success(
                        `Removed ${(res as { deleted_transactions: number }).deleted_transactions} transactions`,
                      );
                      setConfirm(null);
                      qc.invalidateQueries();
                    }}
                  >
                    <Trash2 /> Delete {b.rows_new}
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => setConfirm(null)}>
                    Keep
                  </Button>
                </div>
              ) : (
                <Tooltip content="Undo this import">
                  <Button
                    size="icon-sm"
                    variant="ghost"
                    onClick={() => setConfirm(b.id)}
                    aria-label="Undo import"
                  >
                    <Undo2 />
                  </Button>
                </Tooltip>
              )}
            </div>
          ))}
        </div>
      </CardBody>
    </Card>
  );
}
