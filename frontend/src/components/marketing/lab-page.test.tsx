import { cleanup, render, screen, within } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import type { AnchorHTMLAttributes } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import en from "../../../messages/en.json";
import fa from "../../../messages/fa.json";
import studyData from "@/content/lab/ml-study1.json";
import { LabPage } from "./lab-page";
import { formatNumber, formatPercent, type AppLocale } from "@/lib/format";

vi.mock("@/i18n/navigation", () => ({
  Link: ({
    href,
    children,
    ...props
  }: AnchorHTMLAttributes<HTMLAnchorElement>) => (
    <a href={href as string} {...props}>
      {children}
    </a>
  ),
}));

function renderLab(locale: AppLocale) {
  return render(
    <NextIntlClientProvider
      locale={locale}
      messages={locale === "en" ? en : fa}
    >
      <LabPage />
    </NextIntlClientProvider>,
  );
}

describe("public Lab page", () => {
  afterEach(() => cleanup());

  it.each([
    ["en", "ltr", en],
    ["fa", "rtl", fa],
  ] as const)(
    "renders the published Lab in %s with sane structure",
    (locale, dir, messages) => {
      const { container } = renderLab(locale);
      const main = container.querySelector("main");
      const headings = [
        ...container.querySelectorAll("main h1, main h2, main h3"),
      ];
      const headingLevels = headings.map((heading) =>
        Number(heading.tagName.slice(1)),
      );

      expect(main).toHaveAttribute("lang", locale);
      expect(main).toHaveAttribute("dir", dir);
      expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
        messages.labPage.title,
      );
      expect(screen.getByRole("status")).toHaveTextContent("NEGATIVE");
      expect(headingLevels[0]).toBe(1);
      expect(
        headingLevels
          .slice(1)
          .every((level, index) => level <= headingLevels[index] + 1),
      ).toBe(true);
      expect(container.textContent).not.toMatch(/[۰-۹٠-٩]/);
      expect(container.querySelectorAll("table caption")).toHaveLength(3);
      expect(container.querySelectorAll("table th[scope]")).not.toHaveLength(0);
      expect(container.querySelectorAll(".animate-pulse")).toHaveLength(0);
      expect(
        container.querySelector('[data-series="B1"] [data-lowest-brier="true"]'),
      ).toHaveTextContent(messages.labPage.sections.lowestBrier);
    },
  );

  it.each([
    ["en", en],
    ["fa", fa],
  ] as const)(
    "formats all score and chain table values from the JSON in %s",
    (locale, messages) => {
      renderLab(locale);
      const tables = screen.getAllByRole("table");
      const scoresTable = tables[0];
      const chainTable = tables[2];

      const scoreCaption = scoresTable.querySelector("caption");
      expect(scoreCaption).toHaveTextContent(
        formatNumber(studyData.testUnion.rows, locale),
      );
      expect(scoreCaption).toHaveTextContent(
        formatNumber(studyData.testUnion.positives, locale),
      );

      for (const [series, metrics] of Object.entries(studyData.pooledMetrics)) {
        const row = within(scoresTable).getByRole("row", {
          name: new RegExp(`^${series}\\b`),
        });
        const cells = row.querySelectorAll("td");
        const brierValue = cells[0].querySelector('[dir="ltr"]');
        expect(brierValue).toHaveTextContent(
          formatNumber(metrics.brier, locale, {
            minimumFractionDigits: 6,
            maximumFractionDigits: 6,
          }),
        );
        expect(cells[1]).toHaveTextContent(
          metrics.auc === null
            ? messages.labPage.notAvailable
            : formatNumber(metrics.auc, locale, {
                minimumFractionDigits: 6,
                maximumFractionDigits: 6,
              }),
        );
        expect(cells[2]).toHaveTextContent(
          formatNumber(metrics.ece, locale, {
            minimumFractionDigits: 6,
            maximumFractionDigits: 6,
          }),
        );
      }

      const chainRows = [...chainTable.querySelectorAll("tbody tr")];
      expect(chainRows).toHaveLength(studyData.chains.length);
      for (const chain of studyData.chains) {
        const row = chainRows.find((candidate) =>
          candidate.querySelector("th")?.textContent?.toLowerCase().includes(chain.code),
        );
        expect(row).toBeDefined();
        expect(row?.querySelectorAll("td")[0]).toHaveTextContent(
          formatNumber(chain.positives, locale),
        );
      }

      expect(
        screen.getByText((_, element) =>
          element?.tagName === "P" &&
          (element.textContent ?? "").includes(
            formatPercent(
              studyData.exploratory.trainingHistoryPositiveRate,
              locale,
              { minimumFractionDigits: 2, maximumFractionDigits: 2 },
            ),
          ),
        ),
      ).toBeInTheDocument();
      expect(
        screen.getByText((_, element) =>
          element?.tagName === "P" &&
          (element.textContent ?? "").includes(
            formatPercent(studyData.exploratory.testUnionPositiveRate, locale, {
              minimumFractionDigits: 2,
              maximumFractionDigits: 2,
            }),
          ),
        ),
      ).toBeInTheDocument();
      const foldPhrase = `${formatNumber(studyData.exploratory.foldsWithBothClasses.count, locale)} ${locale === "en" ? "of" : "مورد از"} ${formatNumber(studyData.exploratory.foldsWithBothClasses.total, locale)}${locale === "en" ? " folds" : " بخش"}`;
      expect(
        screen.getByText((_, element) =>
          element?.tagName === "P" && (element.textContent ?? "").includes(foldPhrase),
        ),
      ).toBeInTheDocument();
      expect(messages.labPage.sections.resultsTitle).toBeTruthy();
    },
  );
});
