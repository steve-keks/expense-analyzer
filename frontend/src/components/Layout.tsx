import {
  ArrowLeftRight,
  LayoutDashboard,
  ListFilter,
  Monitor,
  Moon,
  PiggyBank,
  Settings,
  ShieldCheck,
  Sun,
  Upload,
  Wand2,
} from "lucide-react";
import type { ReactNode } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { useHealth } from "@/api/hooks";
import { useTheme, type ThemeChoice } from "@/hooks/useTheme";
import { cn } from "@/lib/utils";
import { Tooltip } from "./ui/primitives";

const NAV = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/transactions", label: "Transactions", icon: ArrowLeftRight },
  { to: "/savings", label: "Savings", icon: PiggyBank },
  { to: "/import", label: "Import", icon: Upload },
  { to: "/rules", label: "Rules", icon: Wand2 },
  { to: "/settings", label: "Settings", icon: Settings },
];

function Logo() {
  return (
    <div className="flex items-center gap-2.5 px-2">
      <div className="grid size-8 place-items-center rounded-[10px] bg-gradient-to-br from-indigo-500 to-violet-500 text-white shadow-md shadow-indigo-500/25">
        <svg
          viewBox="0 0 24 24"
          className="size-[18px]"
          fill="none"
          stroke="currentColor"
          strokeWidth="2.6"
          strokeLinecap="round"
        >
          <path d="M6 17v-5.5M12 17V7M18 17v-3.5" />
        </svg>
      </div>
      <div className="leading-tight">
        <div className="text-[15px] font-semibold tracking-tight">Cost Analyzer</div>
        <div className="text-muted-foreground text-[11px]">Local &amp; private</div>
      </div>
    </div>
  );
}

function ThemeSwitch() {
  const { choice, setChoice } = useTheme();
  const options: { value: ThemeChoice; icon: typeof Sun; label: string }[] = [
    { value: "light", icon: Sun, label: "Light" },
    { value: "dark", icon: Moon, label: "Dark" },
    { value: "system", icon: Monitor, label: "System" },
  ];
  return (
    <div className="bg-muted flex items-center gap-0.5 rounded-xl p-0.5">
      {options.map((o) => (
        <Tooltip key={o.value} content={`${o.label} theme`}>
          <button
            type="button"
            aria-label={`${o.label} theme`}
            onClick={() => setChoice(o.value)}
            className={cn(
              "text-muted-foreground hover:text-foreground grid h-7 flex-1 place-items-center rounded-[10px] transition-all",
              choice === o.value && "bg-card text-foreground shadow-sm",
            )}
          >
            <o.icon className="size-3.5" />
          </button>
        </Tooltip>
      ))}
    </div>
  );
}

function ApiStatus() {
  const { isError, isSuccess } = useHealth();
  return (
    <div className="text-muted-foreground flex items-center gap-2 rounded-xl border border-dashed px-3 py-2 text-[12px]">
      <ShieldCheck className="text-success size-4" />
      <span className="flex-1">Data stays on this machine</span>
      <span
        className={cn(
          "size-2 rounded-full",
          isSuccess && "bg-success shadow-success/20 shadow-[0_0_0_3px]",
          isError && "bg-danger",
          !isError && !isSuccess && "bg-muted-foreground/40",
        )}
        title={isSuccess ? "API ok" : isError ? "API unreachable" : "Connecting…"}
      />
    </div>
  );
}

export function Layout() {
  return (
    <div className="flex min-h-screen">
      <aside className="bg-sidebar sticky top-0 hidden h-screen w-60 shrink-0 flex-col gap-6 border-r px-3 py-5 md:flex">
        <Logo />
        <nav className="flex flex-col gap-0.5">
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                cn(
                  "group text-muted-foreground hover:bg-muted hover:text-foreground flex items-center gap-3 rounded-xl px-3 py-2 text-[14px] font-medium transition-colors",
                  isActive &&
                    "bg-primary-soft text-primary hover:bg-primary-soft hover:text-primary",
                )
              }
            >
              <item.icon className="size-[18px]" strokeWidth={2} />
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto flex flex-col gap-3">
          <ApiStatus />
          <ThemeSwitch />
        </div>
      </aside>
      {/* Mobile top nav */}
      <div className="bg-card/90 fixed inset-x-0 bottom-0 z-40 flex justify-around border-t py-1.5 backdrop-blur md:hidden">
        {NAV.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            className={({ isActive }) =>
              cn(
                "text-muted-foreground flex flex-col items-center gap-0.5 rounded-lg px-2 py-1 text-[10px]",
                isActive && "text-primary",
              )
            }
          >
            <item.icon className="size-5" />
            {item.label}
          </NavLink>
        ))}
      </div>
      <main className="min-w-0 flex-1 pb-20 md:pb-0">
        <Outlet />
      </main>
    </div>
  );
}

export function PageHeader({
  title,
  description,
  actions,
  children,
}: {
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <header className="bg-background/80 sticky top-0 z-30 border-b px-5 py-4 backdrop-blur-xl md:px-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-xl font-semibold tracking-tight md:text-2xl">{title}</h1>
          {description && <p className="text-muted-foreground mt-0.5 text-sm">{description}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
      {children}
    </header>
  );
}

export function PageBody({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div className={cn("mx-auto max-w-[1400px] px-5 py-6 md:px-8", className)}>{children}</div>
  );
}

export function EmptyState({
  icon: Icon = ListFilter,
  title,
  description,
  action,
  className,
}: {
  icon?: typeof ListFilter;
  title: ReactNode;
  description?: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center rounded-2xl border border-dashed px-6 py-14 text-center",
        className,
      )}
    >
      <div className="bg-primary-soft text-primary mb-4 grid size-12 place-items-center rounded-2xl">
        <Icon className="size-6" />
      </div>
      <h3 className="text-base font-semibold">{title}</h3>
      {description && <p className="text-muted-foreground mt-1 max-w-md text-sm">{description}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}
