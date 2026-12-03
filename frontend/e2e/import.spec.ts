import { fileURLToPath } from "node:url";
import { expect, test } from "@playwright/test";

const fixture = (name: string) =>
  fileURLToPath(new URL(`../../backend/tests/fixtures/${name}`, import.meta.url));

test("import → review → dashboard → drill-down, then re-import is deduplicated", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();

  // Upload a Finnish OP export (cp1252, semicolons, comma decimals).
  await page.goto("/import");
  await page.getByTestId("file-input").setInputFiles(fixture("fi_op_2026_09.csv"));

  // Mapping is suggested automatically; continue straight to review.
  const proceed = page.getByTestId("continue-review");
  await expect(proceed).toBeEnabled();
  await proceed.click();

  const progress = page.getByTestId("review-progress");
  await expect(progress).toContainText("54 rows");

  // Fix one merchant group through the category command palette.
  const group = page.locator('[data-testid^="category-"]').first();
  await group.click();
  const search = page.getByPlaceholder("Search categories…");
  await search.fill("Supermarket");
  await search.press("Enter");
  await expect(group).toContainText("Supermarket");

  await page.getByTestId("commit-import").click();
  await expect(page.getByTestId("import-done")).toHaveText("Import complete");
  await expect(page.getByText("54 new transactions added")).toBeVisible();

  // Dashboard shows the imported month.
  await page.getByRole("link", { name: "Open dashboard" }).click();
  await page.getByRole("combobox").first().selectOption("all");
  await expect(page.getByText("Income", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("Monthly trend")).toBeVisible();

  // Every number is traceable: the transactions list holds all imported rows.
  await page.goto("/transactions");
  await expect(page.getByText(/54 transactions/)).toBeVisible();

  // Importing the same file again adds nothing.
  await page.goto("/import");
  await page.getByTestId("file-input").setInputFiles(fixture("fi_op_2026_09.csv"));
  await page.getByTestId("continue-review").click();
  await expect(page.getByText("54 duplicates skipped")).toBeVisible();
});
