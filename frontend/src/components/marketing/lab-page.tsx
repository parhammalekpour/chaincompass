"use client";

import { TriangleAlert } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import studyData from "@/content/lab/ml-study1.json";
import { ContentTable } from "@/components/marketing/content-table";
import { formatNumber, formatPercent, type AppLocale } from "@/lib/format";

const SERIES = ["B0", "B1", "B2", "B3", "M1", "M2", "M3"] as const;
const MODELS = ["M1", "M2", "M3"] as const;
const CHAINS = ["btc", "eth", "sol", "bnb"] as const;

function formatMetric(value: number | null, locale: AppLocale, notAvailable: string) {
  if (value === null) return notAvailable;
  return formatNumber(value, locale, {
    minimumFractionDigits: 6,
    maximumFractionDigits: 6,
  });
}

function formatRate(value: number, locale: AppLocale) {
  return formatPercent(value, locale, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

export function LabPage() {
  const activeLocale = useLocale();
  const locale: AppLocale = activeLocale === "fa" ? "fa" : "en";
  const t = useTranslations("labPage");
  const section = useTranslations("labPage.sections");
  const direction = locale === "fa" ? "rtl" : "ltr";
  const lowestBrier = SERIES.reduce((lowest, series) =>
    studyData.pooledMetrics[series].brier <
    studyData.pooledMetrics[lowest].brier
      ? series
      : lowest,
  );
  const episodeMin = Math.floor(studyData.testUnion.positives / 30);
  const episodeMax = Math.ceil(studyData.testUnion.positives / 30);
  const protocolUrl = `https://github.com/parhammalekpour/chaincompass/blob/${studyData.protocolCommitHash}/docs/ML_PROTOCOL.md`;

  // FA copy awaits native-speaker review.
  return (
    <main
      lang={locale}
      dir={direction}
      className="mx-auto max-w-4xl space-y-10 px-4 py-10 sm:px-6 sm:py-14"
    >
      <header className="space-y-4">
        <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">
          {t("title")}
        </h1>
        <p className="leading-7 text-muted">{t("summary")}</p>
      </header>

      <aside
        role="status"
        className="flex items-start gap-3 rounded-xl border border-amber-500/40 bg-amber-500/10 p-5 text-amber-950 dark:text-amber-100"
      >
        <TriangleAlert className="mt-0.5 size-5 shrink-0" aria-hidden="true" />
        <div className="space-y-1">
          <p className="font-semibold">{studyData.verdict}</p>
          <p className="leading-6">{t("verdictDescription")}</p>
        </div>
      </aside>

      <section className="space-y-3">
        <h2 className="text-2xl font-semibold">{section("questionTitle")}</h2>
        <p className="leading-7">{section("question")}</p>
        <p className="leading-7 text-muted">
          {section("studyDesign", {
            chainCount: formatNumber(studyData.chains.length, locale),
            foldCount: formatNumber(studyData.foldCount, locale),
          })}
        </p>
        <p className="leading-7 text-muted">{section("methods")}</p>
      </section>

      <section className="space-y-5">
        <h2 className="text-2xl font-semibold">{section("resultsTitle")}</h2>
        <ContentTable
          caption={section("resultsCaption", {
            rows: formatNumber(studyData.testUnion.rows, locale),
            positives: formatNumber(studyData.testUnion.positives, locale),
          })}
          headings={[
            section("seriesHeading"),
            section("brierHeading"),
            section("aucHeading"),
            section("eceHeading"),
          ]}
        >
          {SERIES.map((series) => (
            <tr key={series} data-series={series}>
              <th scope="row" className="px-3 py-3 text-start font-medium">
                {series}
              </th>
              <td className="px-3 py-3">
                <span dir="ltr">
                  {formatMetric(
                    studyData.pooledMetrics[series].brier,
                    locale,
                    t("notAvailable"),
                  )}
                </span>
                {series === lowestBrier && (
                  <span
                    data-lowest-brier="true"
                    className="ms-2 inline-flex rounded-full border border-border px-2 py-0.5 text-xs"
                  >
                    {section("lowestBrier")}
                  </span>
                )}
              </td>
              <td className="px-3 py-3" dir="ltr">
                {formatMetric(
                  studyData.pooledMetrics[series].auc,
                  locale,
                  t("notAvailable"),
                )}
              </td>
              <td className="px-3 py-3" dir="ltr">
                {formatMetric(
                  studyData.pooledMetrics[series].ece,
                  locale,
                  t("notAvailable"),
                )}
              </td>
            </tr>
          ))}
        </ContentTable>

        <h3 className="text-lg font-semibold">{section("tierTitle")}</h3>
        <ContentTable
          caption={section("tierTitle")}
          headings={[
            section("modelHeading"),
            section("tierAHeading"),
            section("tierBHeading"),
          ]}
        >
          {MODELS.map((model) => (
            <tr key={model}>
              <th scope="row" className="px-3 py-3 text-start font-medium">
                {section(`models.${model}`)}
              </th>
              <td className="px-3 py-3">
                {studyData.tierResults[model].tierA
                  ? section("met")
                  : section("notMet")}
              </td>
              <td className="px-3 py-3">
                {studyData.tierResults[model].tierB === null
                  ? section("notApplicable")
                  : studyData.tierResults[model].tierB
                    ? section("met")
                    : section("notMet")}
              </td>
            </tr>
          ))}
        </ContentTable>
        <p className="leading-7 text-muted">{section("resultsSummary")}</p>
      </section>

      <section className="space-y-3">
        <h2 className="text-2xl font-semibold">{section("meaningTitle")}</h2>
        <p className="leading-7 text-muted">{section("meaning")}</p>
      </section>

      <section className="space-y-3">
        <h2 className="text-2xl font-semibold">{section("limitsTitle")}</h2>
        <ul className="list-disc space-y-2 ps-6 leading-7 text-muted">
          <li>
            {section("clustered", {
              positives: formatNumber(studyData.testUnion.positives, locale),
              episodeMin: formatNumber(episodeMin, locale),
              episodeMax: formatNumber(episodeMax, locale),
            })}
          </li>
          <li>{section("bnb")}</li>
          <li>{section("direction")}</li>
          <li>{section("choices")}</li>
        </ul>
        <ContentTable
          caption={section("chainsHeading")}
          headings={[
            section("chainHeading"),
            section("positiveHeading"),
            section("statusHeading"),
          ]}
        >
          {CHAINS.map((code) => {
            const chain = studyData.chains.find((item) => item.code === code);
            if (!chain) {
              throw new Error(`Missing published test count for ${code}.`);
            }
            return (
              <tr key={code}>
                <th scope="row" className="px-3 py-3 text-start font-medium">
                  {section(`chains.${code}`)}
                </th>
                <td className="px-3 py-3" dir="ltr">
                  {formatNumber(chain.positives, locale)}
                </td>
                <td className="px-3 py-3">
                  {chain.informative
                    ? section("informative")
                    : section("descriptive")}
                </td>
              </tr>
            );
          })}
        </ContentTable>
      </section>

      <section className="space-y-3">
        <h2 className="text-2xl font-semibold">{section("notesTitle")}</h2>
        <p className="leading-7 text-muted">
          {section("notes", {
            trainingRate: formatRate(
              studyData.exploratory.trainingHistoryPositiveRate,
              locale,
            ),
            testRate: formatRate(studyData.exploratory.testUnionPositiveRate, locale),
            bothClassCount: formatNumber(
              studyData.exploratory.foldsWithBothClasses.count,
              locale,
            ),
            foldCount: formatNumber(
              studyData.exploratory.foldsWithBothClasses.total,
              locale,
            ),
          })}
        </p>
        <a
          href="https://github.com/parhammalekpour/chaincompass/blob/main/docs/ML_DIAGNOSTICS.md"
          target="_blank"
          rel="noopener noreferrer"
          className="text-primary underline-offset-4 hover:underline"
        >
          {section("diagnosticsLink")}
        </a>
      </section>

      <section className="space-y-3">
        <h2 className="text-2xl font-semibold">{section("nextTitle")}</h2>
        <p className="leading-7 text-muted">{section("next")}</p>
      </section>

      <section className="space-y-3">
        <h2 className="text-2xl font-semibold">{section("linksTitle")}</h2>
        <ul className="list-disc space-y-2 ps-6 leading-7">
          <li>
            <a
              href={protocolUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="text-primary underline-offset-4 hover:underline"
            >
              {section("protocolLink")}
            </a>{" "}
            <code dir="ltr">{studyData.protocolCommitHash.slice(0, 7)}</code>
          </li>
          <li>
            <a
              href="https://github.com/parhammalekpour/chaincompass/blob/main/docs/ML_RESULTS.md"
              target="_blank"
              rel="noopener noreferrer"
              className="text-primary underline-offset-4 hover:underline"
            >
              {section("resultsLink")}
            </a>
          </li>
          <li>
            <a
              href="https://github.com/parhammalekpour/chaincompass/blob/main/docs/research/ml_study1_results.json"
              target="_blank"
              rel="noopener noreferrer"
              className="text-primary underline-offset-4 hover:underline"
            >
              {section("dataLink")}
            </a>
          </li>
        </ul>
        <p className="text-sm text-muted">
          {section("datasetHash")}:{" "}
          <code dir="ltr" className="break-all">
            {studyData.datasetHash.slice(0, 12)}
          </code>
        </p>
        <p className="text-sm text-muted">
          {section("protocolCommit")}:{" "}
          <code dir="ltr">{studyData.protocolCommitHash.slice(0, 7)}</code>
        </p>
      </section>
    </main>
  );
}
