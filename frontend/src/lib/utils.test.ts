import { describe, expect, it } from "vitest";
import {
  escapeHtml,
  eur,
  formatDate,
  formatMonth,
  monthBounds,
  parseEurInput,
  percent,
} from "./utils";

const nbsp = (s: string) => s.replace(/[\u00a0\u202f]/g, " ");

describe("eur", () => {
  it("uses the Finnish locale", () => {
    expect(nbsp(eur(123456))).toBe("1 234,56 €");
    expect(nbsp(eur(-1250))).toBe("-12,50 €");
    expect(nbsp(eur(0))).toBe("0,00 €");
  });
  it("supports compact and signed output", () => {
    expect(nbsp(eur(123456, { compact: true }))).toBe("1 235 €");
    expect(nbsp(eur(500, { sign: true }))).toBe("+5,00 €");
  });
  it("shows a dash for missing values", () => {
    expect(eur(null)).toBe("–");
  });
});

describe("formatting helpers", () => {
  it("formats dates, months and percentages", () => {
    expect(formatDate("2026-09-03")).toBe("3.9.2026");
    expect(formatMonth("2026-09")).toBe("Sep 26");
    expect(formatMonth("2026-09", true)).toBe("Sep 2026");
    expect(nbsp(percent(0.2))).toBe("20 %");
  });
  it("computes month bounds", () => {
    expect(monthBounds("2026-02")).toEqual({ from: "2026-02-01", to: "2026-02-28" });
  });
  it("parses typed amounts to cents without floats drifting", () => {
    expect(parseEurInput("12,50")).toBe(1250);
    expect(parseEurInput("1 234,5 €")).toBe(123450);
    expect(parseEurInput("0.1")).toBe(10);
    expect(parseEurInput("")).toBeNull();
    expect(parseEurInput("abc")).toBeNull();
  });
});

describe("escapeHtml", () => {
  it("neutralizes markup in names shown in chart tooltips", () => {
    expect(escapeHtml('<img src=x onerror="alert(1)">')).toBe(
      "&lt;img src=x onerror=&quot;alert(1)&quot;&gt;",
    );
    expect(escapeHtml("Tom & Jerry's › Café")).toBe("Tom &amp; Jerry&#39;s › Café");
    expect(escapeHtml(undefined)).toBe("");
  });
});
