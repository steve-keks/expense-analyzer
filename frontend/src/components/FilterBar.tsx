import { CalendarRange, Check, Filter, RotateCcw, Wallet } from "lucide-react";
import { useAccounts, useCategoryOptions } from "@/api/hooks";
import { activeFilterCount, PRESET_LABELS, useFilters, type RangePreset } from "@/hooks/useFilters";
import { cn } from "@/lib/utils";
import {
  Badge,
  Button,
  ColorDot,
  Field,
  Input,
  NativeSelect,
  Popover,
  PopoverContent,
  PopoverTrigger,
  Segmented,
} from "./ui/primitives";

export function FilterBar() {
  const { filters, setFilters, reset } = useFilters();
  const { data: accounts = [] } = useAccounts();
  const { data: options = [] } = useCategoryOptions();
  const tops = options.filter((o) => o.id === o.top_id && o.kind === "expense");
  const count = activeFilterCount(filters);

  const toggle = (list: number[], id: number) =>
    list.includes(id) ? list.filter((x) => x !== id) : [...list, id];

  return (
    <div className="mt-4 flex flex-wrap items-center gap-2">
      <div className="relative">
        <CalendarRange className="text-muted-foreground pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2" />
        <NativeSelect
          aria-label="Date range"
          value={filters.preset}
          onChange={(e) => setFilters({ preset: e.target.value as RangePreset })}
          className="h-8 w-44 pl-9 text-[13px]"
        >
          {Object.entries(PRESET_LABELS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </NativeSelect>
      </div>
      {filters.preset === "custom" && (
        <div className="flex items-center gap-1.5">
          <Input
            type="date"
            aria-label="From"
            value={filters.customFrom}
            onChange={(e) => setFilters({ customFrom: e.target.value })}
            className="h-8 w-36 text-[13px]"
          />
          <span className="text-muted-foreground">–</span>
          <Input
            type="date"
            aria-label="To"
            value={filters.customTo}
            onChange={(e) => setFilters({ customTo: e.target.value })}
            className="h-8 w-36 text-[13px]"
          />
        </div>
      )}

      {accounts.length > 1 && (
        <Popover>
          <PopoverTrigger asChild>
            <Button variant="outline" size="sm">
              <Wallet />
              {filters.accountIds.length
                ? `${filters.accountIds.length} account${filters.accountIds.length > 1 ? "s" : ""}`
                : "All accounts"}
            </Button>
          </PopoverTrigger>
          <PopoverContent className="w-60 p-1.5">
            {accounts.map((a) => (
              <button
                key={a.id}
                type="button"
                onClick={() => setFilters({ accountIds: toggle(filters.accountIds, a.id) })}
                className="hover:bg-muted flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-sm"
              >
                <span
                  className={cn(
                    "grid size-4 place-items-center rounded border",
                    filters.accountIds.includes(a.id) && "border-primary bg-primary text-white",
                  )}
                >
                  {filters.accountIds.includes(a.id) && <Check className="size-3" />}
                </span>
                {a.name}
                <span className="text-muted-foreground ml-auto text-xs capitalize">{a.type}</span>
              </button>
            ))}
          </PopoverContent>
        </Popover>
      )}

      <Popover>
        <PopoverTrigger asChild>
          <Button variant="outline" size="sm">
            <Filter />
            Categories
            {filters.excludeCategories.length + filters.includeCategories.length > 0 && (
              <Badge tone="primary">
                {filters.includeCategories.length
                  ? `only ${filters.includeCategories.length}`
                  : `−${filters.excludeCategories.length}`}
              </Badge>
            )}
          </Button>
        </PopoverTrigger>
        <PopoverContent className="w-80 p-3">
          <p className="text-muted-foreground mb-2 text-xs">
            Click to <b>exclude</b> a category. Shift-click to show <b>only</b> selected ones.
          </p>
          <div className="grid max-h-72 scrollbar-thin grid-cols-2 gap-1 overflow-y-auto">
            {tops.map((c) => {
              const excluded = filters.excludeCategories.includes(c.id);
              const included = filters.includeCategories.includes(c.id);
              return (
                <button
                  key={c.id}
                  type="button"
                  onClick={(e) =>
                    e.shiftKey
                      ? setFilters({
                          includeCategories: toggle(filters.includeCategories, c.id),
                          excludeCategories: [],
                        })
                      : setFilters({
                          excludeCategories: toggle(filters.excludeCategories, c.id),
                          includeCategories: [],
                        })
                  }
                  className={cn(
                    "hover:bg-muted flex items-center gap-2 rounded-lg border border-transparent px-2 py-1.5 text-left text-[13px]",
                    excluded && "text-muted-foreground line-through opacity-60",
                    included && "border-primary/40 bg-primary-soft",
                  )}
                >
                  <ColorDot color={c.color} />
                  <span className="truncate">{c.name}</span>
                </button>
              );
            })}
          </div>
        </PopoverContent>
      </Popover>

      <Segmented
        value={filters.essential}
        onChange={(essential) => setFilters({ essential })}
        options={[
          { value: "all", label: "All" },
          { value: "essential", label: "Essential" },
          { value: "discretionary", label: "Discretionary" },
        ]}
      />
      {(count > 0 || filters.preset !== "12m") && (
        <Button variant="ghost" size="sm" onClick={reset}>
          <RotateCcw /> Reset
        </Button>
      )}
    </div>
  );
}

export function DateField({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
}) {
  return (
    <Field label={label}>
      <Input type="date" value={value} onChange={(e) => onChange(e.target.value)} />
    </Field>
  );
}
