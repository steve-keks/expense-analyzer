import { createContext, useContext, useMemo, useState, type ReactNode } from "react";
import type { Filters } from "@/api/types";
import { isoDate } from "@/lib/utils";

export type RangePreset = "month" | "3m" | "6m" | "12m" | "year" | "all" | "custom";

export interface GlobalFilters {
  preset: RangePreset;
  customFrom: string;
  customTo: string;
  accountIds: number[];
  excludeCategories: number[];
  includeCategories: number[];
  essential: "all" | "essential" | "discretionary";
}

const DEFAULTS: GlobalFilters = {
  preset: "12m",
  customFrom: "",
  customTo: "",
  accountIds: [],
  excludeCategories: [],
  includeCategories: [],
  essential: "all",
};

export const PRESET_LABELS: Record<RangePreset, string> = {
  month: "This month",
  "3m": "Last 3 months",
  "6m": "Last 6 months",
  "12m": "Last 12 months",
  year: "This year",
  all: "All time",
  custom: "Custom",
};

/** Convert the UI state into the API's filter body. */
export function toApiFilters(f: GlobalFilters, today = new Date()): Filters {
  const range: { date_from?: string | null; date_to?: string | null } = {};
  const monthsBack = (n: number) =>
    isoDate(new Date(today.getFullYear(), today.getMonth() - (n - 1), 1));
  switch (f.preset) {
    case "month":
      range.date_from = monthsBack(1);
      break;
    case "3m":
      range.date_from = monthsBack(3);
      break;
    case "6m":
      range.date_from = monthsBack(6);
      break;
    case "12m":
      range.date_from = monthsBack(12);
      break;
    case "year":
      range.date_from = `${today.getFullYear()}-01-01`;
      break;
    case "custom":
      range.date_from = f.customFrom || null;
      range.date_to = f.customTo || null;
      break;
  }
  return {
    ...range,
    account_ids: f.accountIds,
    include_categories: f.includeCategories,
    exclude_categories: f.excludeCategories,
    essential: f.essential,
  };
}

const Ctx = createContext<{
  filters: GlobalFilters;
  setFilters: (patch: Partial<GlobalFilters>) => void;
  reset: () => void;
  api: Filters;
} | null>(null);

export function FiltersProvider({ children }: { children: ReactNode }) {
  const [filters, set] = useState<GlobalFilters>(() => {
    try {
      return { ...DEFAULTS, ...JSON.parse(localStorage.getItem("filters") ?? "{}") };
    } catch {
      return DEFAULTS;
    }
  });
  const value = useMemo(() => {
    const save = (next: GlobalFilters) => {
      localStorage.setItem("filters", JSON.stringify(next));
      set(next);
    };
    return {
      filters,
      setFilters: (patch: Partial<GlobalFilters>) => save({ ...filters, ...patch }),
      reset: () => save(DEFAULTS),
      api: toApiFilters(filters),
    };
  }, [filters]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useFilters() {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useFilters outside FiltersProvider");
  return ctx;
}

export function activeFilterCount(f: GlobalFilters) {
  return (
    (f.accountIds.length ? 1 : 0) +
    (f.excludeCategories.length ? 1 : 0) +
    (f.includeCategories.length ? 1 : 0) +
    (f.essential !== "all" ? 1 : 0)
  );
}
