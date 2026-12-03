import { useCallback } from "react";
import { useNavigate } from "react-router-dom";
import { useFilters } from "@/hooks/useFilters";

export interface Drill {
  category?: number;
  month?: string;
  merchant?: string;
  flow?: "income" | "expense";
  from?: string | null;
  to?: string | null;
  ids?: number[];
  title?: string;
}

/** Open the transactions behind any number on screen (spec: one click to the source). */
export function useDrilldown() {
  const navigate = useNavigate();
  const { api } = useFilters();
  return useCallback(
    (drill: Drill) => {
      const params = new URLSearchParams();
      if (drill.category !== undefined) params.set("category", String(drill.category));
      if (drill.merchant) params.set("merchant", drill.merchant);
      if (drill.flow) params.set("flow", drill.flow);
      if (drill.month) {
        params.set("month", drill.month);
      } else if (!drill.ids) {
        const from = drill.from !== undefined ? drill.from : api.date_from;
        const to = drill.to !== undefined ? drill.to : api.date_to;
        if (from) params.set("from", from);
        if (to) params.set("to", to);
      }
      if (!drill.ids) {
        if (api.account_ids?.length) params.set("accounts", api.account_ids.join(","));
        if (api.essential && api.essential !== "all") params.set("essential", api.essential);
        if (api.exclude_categories?.length) params.set("exclude", api.exclude_categories.join(","));
        if (drill.category === undefined && api.include_categories?.length)
          params.set("category", api.include_categories.join(","));
        params.set("analysis", "1");
      }
      navigate(`/transactions?${params}`, {
        state: drill.ids ? { ids: drill.ids, title: drill.title } : undefined,
      });
    },
    [navigate, api],
  );
}
