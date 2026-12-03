import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { client, unwrap } from "./client";
import type {
  Account,
  BankProfile,
  Category,
  CategoryOption,
  Dashboard,
  Filters,
  ImportBatch,
  Preferences,
  SavingsOverview,
  SearchRequest,
  SearchResult,
} from "./types";

/** Every mutation that changes transactions or categories invalidates derived data. */
export function useInvalidateAll() {
  const qc = useQueryClient();
  return () => qc.invalidateQueries();
}

function onError(error: Error) {
  toast.error(error.message);
}

export const useHealth = () =>
  useQuery({
    queryKey: ["health"],
    queryFn: () => unwrap(client.GET("/api/health")),
    retry: 1,
  });

export const useCategories = () =>
  useQuery({
    queryKey: ["categories"],
    queryFn: async () => (await unwrap(client.GET("/api/categories"))) as Category[],
  });

export const useCategoryOptions = () =>
  useQuery({
    queryKey: ["category-options"],
    queryFn: async () =>
      (await unwrap(client.GET("/api/analytics/category-options"))) as unknown as CategoryOption[],
    staleTime: 60_000,
  });

export const useAccounts = () =>
  useQuery({
    queryKey: ["accounts"],
    queryFn: async () => (await unwrap(client.GET("/api/accounts"))) as unknown as Account[],
  });

export const useProfiles = () =>
  useQuery({
    queryKey: ["profiles"],
    queryFn: async () => (await unwrap(client.GET("/api/profiles"))) as unknown as BankProfile[],
  });

export const useBatches = () =>
  useQuery({
    queryKey: ["batches"],
    queryFn: async () =>
      (await unwrap(client.GET("/api/imports/batches"))) as unknown as ImportBatch[],
  });

export const useDashboard = (filters: Filters) =>
  useQuery({
    queryKey: ["dashboard", filters],
    queryFn: async () =>
      (await unwrap(
        client.POST("/api/analytics/dashboard", { body: filters }),
      )) as unknown as Dashboard,
    placeholderData: keepPreviousData,
  });

export const useTransactions = (body: SearchRequest) =>
  useQuery({
    queryKey: ["transactions", body],
    queryFn: async () =>
      (await unwrap(client.POST("/api/transactions/search", { body }))) as unknown as SearchResult,
    placeholderData: keepPreviousData,
  });

export const useSavings = () =>
  useQuery({
    queryKey: ["savings"],
    queryFn: async () => (await unwrap(client.GET("/api/savings"))) as unknown as SavingsOverview,
  });

export const usePreferences = () =>
  useQuery({
    queryKey: ["preferences"],
    queryFn: async () => (await unwrap(client.GET("/api/preferences"))) as unknown as Preferences,
  });

export const useRules = (source: "all" | "user" | "seed") =>
  useQuery({
    queryKey: ["rules", source],
    queryFn: async () =>
      (await unwrap(
        client.GET("/api/rules", { params: { query: { source } } }),
      )) as unknown as (Record<string, unknown> & {
        id: number;
        priority: number;
        match_field: string;
        match_type: string;
        pattern: string;
        amount_min: number | null;
        amount_max: number | null;
        category_id: number;
        created_from: string;
        hit_count: number;
        category_path: string;
        category_color: string | null;
        description: string;
      })[],
  });

export const useLlmStatus = (enabled: boolean) =>
  useQuery({
    queryKey: ["llm-status"],
    queryFn: async () =>
      (await unwrap(client.GET("/api/llm/status"))) as {
        available: boolean;
        model: string;
        models?: string[];
        model_installed?: boolean;
        reason?: string;
      },
    enabled,
  });

export function useSavePreferences() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (updates: Partial<Preferences>) =>
      unwrap(client.PUT("/api/preferences", { body: updates as Record<string, unknown> })),
    onSuccess: () => invalidate(),
    onError,
  });
}

export function useUpdateTransaction() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({
      id,
      ...body
    }: {
      id: number;
      category_id?: number | null;
      set_category?: boolean;
      note?: string;
      is_excluded?: boolean;
      is_transfer?: boolean;
      apply_to_merchant?: boolean;
      create_rule?: boolean;
    }) =>
      unwrap(client.PATCH("/api/transactions/{tx_id}", { params: { path: { tx_id: id } }, body })),
    onSuccess: () => invalidate(),
    onError,
  });
}

export function useBulkUpdate() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (body: {
      ids: number[];
      category_id?: number | null;
      set_category?: boolean;
      is_excluded?: boolean;
    }) => unwrap(client.POST("/api/transactions/bulk", { body })),
    onSuccess: () => invalidate(),
    onError,
  });
}

export function useFindingState() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({ key, action }: { key: string; action: string }) =>
      unwrap(
        client.POST("/api/savings/state/{key}", { params: { path: { key } }, body: { action } }),
      ),
    onSuccess: () => invalidate(),
    onError,
  });
}
