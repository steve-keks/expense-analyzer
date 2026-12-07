import "@fontsource-variable/inter";
import "./index.css";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Toaster } from "sonner";
import { Layout } from "./components/Layout";
import { TooltipProvider } from "./components/ui/primitives";
import { FiltersProvider } from "./hooks/useFilters";
import { useIsDark } from "./hooks/useTheme";
import DashboardPage from "./pages/Dashboard";
import ImportPage from "./pages/Import";
import RulesPage from "./pages/Rules";
import SavingsPage from "./pages/Savings";
import SettingsPage from "./pages/Settings";
import TransactionsPage from "./pages/Transactions";

const queryClient = new QueryClient({
  defaultOptions: { queries: { refetchOnWindowFocus: false, staleTime: 10_000 } },
});

function ThemedToaster() {
  const dark = useIsDark();
  return (
    <Toaster
      theme={dark ? "dark" : "light"}
      position="bottom-right"
      toastOptions={{ className: "!rounded-xl !font-sans" }}
      richColors
    />
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        <FiltersProvider>
          <BrowserRouter>
            <Routes>
              <Route element={<Layout />}>
                <Route index element={<DashboardPage />} />
                <Route path="transactions" element={<TransactionsPage />} />
                <Route path="import" element={<ImportPage />} />
                <Route path="savings" element={<SavingsPage />} />
                <Route path="rules" element={<RulesPage />} />
                <Route path="settings" element={<SettingsPage />} />
                <Route path="*" element={<DashboardPage />} />
              </Route>
            </Routes>
          </BrowserRouter>
          <ThemedToaster />
        </FiltersProvider>
      </TooltipProvider>
    </QueryClientProvider>
  </StrictMode>,
);
