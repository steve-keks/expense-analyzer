import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

const eurFormatter = new Intl.NumberFormat("fi-FI", {
  style: "currency",
  currency: "EUR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const eurCompact = new Intl.NumberFormat("fi-FI", {
  style: "currency",
  currency: "EUR",
  maximumFractionDigits: 0,
});

/** Format integer cents with the Finnish locale: `1 234,56 €`. */
export function eur(
  cents: number | null | undefined,
  opts: { compact?: boolean; sign?: boolean } = {},
) {
  if (cents === null || cents === undefined || Number.isNaN(cents)) return "–";
  const formatter = opts.compact ? eurCompact : eurFormatter;
  const text = formatter.format(cents / 100).replace(/−/g, "-");
  return opts.sign && cents > 0 ? `+${text}` : text;
}

export function percent(value: number | null | undefined, digits = 0) {
  if (value === null || value === undefined || Number.isNaN(value)) return "–";
  return new Intl.NumberFormat("fi-FI", {
    style: "percent",
    maximumFractionDigits: digits,
    minimumFractionDigits: digits,
  })
    .format(value)
    .replace(/−/g, "-");
}

export function formatDate(iso: string | null | undefined) {
  if (!iso) return "–";
  const [y, m, d] = iso.slice(0, 10).split("-");
  return `${Number(d)}.${Number(m)}.${y}`;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function formatMonth(month: string, long = false) {
  const [y, m] = month.split("-");
  const name = MONTHS[Number(m) - 1];
  return long ? `${name} ${y}` : `${name} ${y.slice(2)}`;
}

export function monthBounds(month: string) {
  const [y, m] = month.split("-").map(Number);
  const last = new Date(y, m, 0).getDate();
  return { from: `${month}-01`, to: `${month}-${String(last).padStart(2, "0")}` };
}

export function isoDate(d: Date) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** Parse a user-typed EUR amount (`12,50`, `1 234,5`, `12.5`) into cents. */
export function parseEurInput(text: string): number | null {
  const cleaned = text.replace(/[\s\u00a0€]/g, "").replace(",", ".");
  if (!cleaned) return null;
  const value = Number(cleaned);
  return Number.isFinite(value) ? Math.round(value * 100) : null;
}

const HTML_ESCAPES: Record<string, string> = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;",
};

/** Escape text for insertion into an HTML string (e.g. ECharts tooltip formatters). */
export function escapeHtml(text: unknown): string {
  return String(text ?? "").replace(/[&<>"']/g, (c) => HTML_ESCAPES[c]);
}

export function pluralize(n: number, one: string, many = `${one}s`) {
  return `${n.toLocaleString("fi-FI")} ${n === 1 ? one : many}`;
}
