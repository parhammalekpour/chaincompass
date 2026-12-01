import { mkdir, readFile, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = new URL("../../", import.meta.url);
const studyPath = new URL("docs/research/ml_study1_results.json", root);
const diagnosticsPath = new URL("docs/research/ml_diagnostics1.json", root);
const outputPath = new URL("frontend/src/content/lab/ml-study1.json", root);
const protocolCommitHash = "08da59e507fedddf227f9e80dfd66b34d859ef70";
const seriesNames = ["B0", "B1", "B2", "B3", "M1", "M2", "M3"];
const modelNames = ["M1", "M2", "M3"];
const comparatorNames = ["B1", "B2", "B3"];

async function readJson(path) {
  return JSON.parse(await readFile(path, "utf8"));
}

export async function buildLabContent() {
  const [study, diagnostics] = await Promise.all([
    readJson(studyPath),
    readJson(diagnosticsPath),
  ]);
  if (study.metadata.protocol_commit_hash !== protocolCommitHash) {
    throw new Error("Study 1 protocol commit does not match the published protocol.");
  }
  const chainPositiveCounts = study.informativeness.positive_counts_by_chain;
  const informativeChains = new Set(study.informativeness.informative_chains);
  const bothClassFoldCount = diagnostics.per_fold.filter(
    (fold) => fold.test_positives > 0 && fold.test_positives < fold.test_rows,
  ).length;

  return {
    verdict: study.verdict.label,
    tierResults: Object.fromEntries(
      modelNames.map((model) => [
        model,
        {
          tierA: comparatorNames.every(
            (comparator) => study.criteria[model][comparator].tier_a,
          ),
          tierB: model === "M1" ? study.verdict.tier_b_m1 : null,
        },
      ]),
    ),
    pooledMetrics: Object.fromEntries(
      seriesNames.map((series) => [
        series,
        {
          brier: study.metrics.pooled[series].brier,
          auc: study.metrics.pooled[series].auc,
          ece: study.metrics.pooled[series].ece,
        },
      ]),
    ),
    chains: Object.entries(chainPositiveCounts).map(([code, positives]) => ({
      code,
      positives,
      informative: informativeChains.has(code),
    })),
    testUnion: {
      rows: study.dataset.test_rows,
      positives: study.dataset.test_positive_labels,
    },
    datasetHash: study.metadata.dataset_hash,
    foldCount: study.fold_diagnostics.length,
    protocolCommitHash,
    exploratory: {
      trainingHistoryPositiveRate:
        diagnostics.training_history_vs_test_union.training_positive_rate,
      testUnionPositiveRate:
        diagnostics.training_history_vs_test_union.test_positive_rate,
      foldsWithBothClasses: {
        count: bothClassFoldCount,
        total: diagnostics.per_fold.length,
      },
    },
  };
}

export async function serializeLabContent() {
  return `${JSON.stringify(await buildLabContent(), null, 2)}\n`;
}

const isDirectExecution =
  process.argv[1] !== undefined &&
  fileURLToPath(import.meta.url) === resolve(process.argv[1]);

if (isDirectExecution) {
  const expected = await serializeLabContent();
  const checkOnly = process.argv.includes("--check");
  if (checkOnly) {
    const actual = await readFile(outputPath, "utf8");
    if (actual !== expected) {
      console.error("Lab content drift detected; run node scripts/sync-lab-data.mjs.");
      process.exitCode = 1;
    } else {
      console.log("Lab content is synchronized with the published results.");
    }
  } else {
    await mkdir(fileURLToPath(new URL(".", outputPath)), { recursive: true });
    await writeFile(outputPath, expected, "utf8");
    console.log("Synchronized frontend/src/content/lab/ml-study1.json.");
  }
}
