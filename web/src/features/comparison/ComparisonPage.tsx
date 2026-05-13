import { useMutation } from "@tanstack/react-query";
import { useMemo, useState } from "react";

import { positioningApi } from "@/api/endpoints/positioning";
import type {
  EvaluateResponse,
  MethodMetrics,
  PredictAllResponse,
} from "@/api/types";
import { useZonesQuery } from "@/features/zones/zonesQueries";
import { getErrorMessage } from "@/lib/errorMessages";

const formatPct = (v: number): string => `${(v * 100).toFixed(1)}%`;
const formatMs = (ms: number): string =>
  ms >= 1 ? `${ms.toFixed(2)} ms` : `${(ms * 1000).toFixed(1)} µs`;

const familyOrder: Record<string, number> = {
  proximity: 0,
  fingerprinting_deterministic: 1,
  fingerprinting_probabilistic: 2,
  fingerprinting_ml: 3,
};

const sortMethods = (methods: MethodMetrics[]): MethodMetrics[] =>
  [...methods].sort(
    (a, b) =>
      (familyOrder[a.family] ?? 99) - (familyOrder[b.family] ?? 99) ||
      a.display_name.localeCompare(b.display_name),
  );

/** Detection Probability per zone = recall = TP / (TP + FN) для строки confusion_matrix.
 * Это ключевая метрика ISO/IEC 18305:2016 для сравнительного анализа методов
 * indoor positioning: «вероятность корректного обнаружения зоны».
 */
const detectionProbability = (
  cm: number[][],
  zoneIdx: number,
): number | null => {
  const row = cm[zoneIdx];
  if (!row) return null;
  const total = row.reduce((s, v) => s + v, 0);
  if (total === 0) return null;
  const tp = row[zoneIdx] ?? 0;
  return tp / total;
};

const dpColor = (dp: number | null): string => {
  if (dp === null) return "transparent";
  if (dp >= 0.9) return "rgba(56,161,105,0.20)";
  if (dp >= 0.7) return "rgba(245,166,35,0.18)";
  return "rgba(229,62,62,0.18)";
};

export const ComparisonPage = (): JSX.Element => {
  const [kFolds, setKFolds] = useState(5);
  const zonesQuery = useZonesQuery();
  const [predictionInput, setPredictionInput] = useState<string>(
    '{"AA:BB:CC:DD:EE:01": -45, "AA:BB:CC:DD:EE:02": -67}',
  );
  const [predictResult, setPredictResult] = useState<PredictAllResponse | null>(
    null,
  );
  const [predictError, setPredictError] = useState<string | null>(null);

  const evaluateMut = useMutation<EvaluateResponse, unknown, number>({
    mutationFn: (k) => positioningApi.evaluate(k),
  });

  const predictMut = useMutation<
    PredictAllResponse,
    unknown,
    Record<string, number>
  >({
    mutationFn: (vec) => positioningApi.predictAll(vec),
    onSuccess: (data) => {
      setPredictResult(data);
      setPredictError(null);
    },
    onError: (err) => {
      setPredictError(getErrorMessage(err));
      setPredictResult(null);
    },
  });

  const handlePredict = (): void => {
    try {
      const parsed = JSON.parse(predictionInput);
      if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
        setPredictError("Ожидается JSON-объект BSSID → dBm");
        return;
      }
      const vec: Record<string, number> = {};
      for (const [k, v] of Object.entries(parsed as Record<string, unknown>)) {
        if (typeof v !== "number") {
          setPredictError(`Значение для ${k} должно быть числом`);
          return;
        }
        vec[k] = v;
      }
      predictMut.mutate(vec);
    } catch (e) {
      setPredictError(`Невалидный JSON: ${e instanceof Error ? e.message : e}`);
    }
  };

  const eval_ = evaluateMut.data;
  const evalSorted = eval_ ? sortMethods(eval_.methods) : [];

  const zoneNameById = useMemo(() => {
    const map = new Map<number, string>();
    for (const z of zonesQuery.data ?? []) map.set(z.id, z.name);
    return map;
  }, [zonesQuery.data]);

  // Объединение zone_id_order по всем методам — на случай, если разные
  // методы вернули разный порядок (фактически они одинаковы, но защищаемся).
  const allZoneIds = useMemo(() => {
    if (!eval_) return [] as number[];
    const set = new Set<number>();
    for (const m of eval_.methods) for (const zid of m.zone_id_order) set.add(zid);
    return [...set].sort((a, b) => a - b);
  }, [eval_]);

  return (
    <div>
      <h1 style={{ margin: 0, marginBottom: "var(--space-4)" }}>
        Сравнение методов позиционирования
      </h1>
      <p style={{ color: "var(--color-fg-muted)", marginTop: 0 }}>
        Анализ четырёх семейств методов indoor positioning на единой
        калибровочной выборке (RSSI fingerprints из БД). Все методы работают
        на одном RSSI-векторе от существующих корпоративных Wi-Fi точек —
        сравниваются принципы обработки сигнала.
      </p>

      {/* ─── k-fold CV evaluation ─── */}
      <section
        style={{
          marginTop: "var(--space-5)",
          padding: "var(--space-4)",
          background: "var(--color-surface)",
          border: "1px solid var(--color-border)",
          borderRadius: "var(--radius-md)",
        }}
      >
        <h2 style={{ marginTop: 0 }}>Stratified k-fold cross-validation</h2>
        <div
          style={{
            display: "flex",
            gap: "var(--space-3)",
            alignItems: "center",
            flexWrap: "wrap",
          }}
        >
          <label style={{ fontSize: 14 }}>
            k-folds:{" "}
            <input
              type="number"
              min={2}
              max={10}
              value={kFolds}
              onChange={(e) => setKFolds(Number(e.target.value) || 5)}
              style={{
                width: 60,
                padding: "var(--space-2)",
                border: "1px solid var(--color-border)",
                borderRadius: "var(--radius-sm)",
              }}
            />
          </label>
          <button
            type="button"
            onClick={() => evaluateMut.mutate(kFolds)}
            disabled={evaluateMut.isPending}
            style={{
              padding: "var(--space-2) var(--space-4)",
              background: "var(--color-primary)",
              color: "#fff",
              border: "none",
              borderRadius: "var(--radius-sm)",
              cursor: evaluateMut.isPending ? "wait" : "pointer",
            }}
          >
            {evaluateMut.isPending ? "Считаю…" : "Запустить сравнение"}
          </button>
          {evaluateMut.isError && (
            <span style={{ color: "var(--color-danger)", fontSize: 13 }}>
              {getErrorMessage(evaluateMut.error)}
            </span>
          )}
        </div>

        {eval_ !== undefined && (
          <>
            <div
              style={{
                marginTop: "var(--space-3)",
                fontSize: 13,
                color: "var(--color-fg-muted)",
              }}
            >
              Выборка: {eval_.n_calibration_samples} калибровочных точек ·{" "}
              {eval_.n_zones} зон · k = {eval_.n_folds_used}
              {eval_.notes.length > 0 && (
                <ul style={{ marginTop: 4 }}>
                  {eval_.notes.map((n) => (
                    <li key={n}>{n}</li>
                  ))}
                </ul>
              )}
            </div>

            <table
              style={{
                width: "100%",
                marginTop: "var(--space-3)",
                borderCollapse: "collapse",
                fontSize: 14,
              }}
            >
              <thead>
                <tr style={{ background: "var(--color-surface-muted)" }}>
                  <th style={th}>Метод</th>
                  <th style={th}>Семейство</th>
                  <th style={thNum}>Accuracy</th>
                  <th style={thNum}>Precision</th>
                  <th style={thNum}>Recall</th>
                  <th style={thNum}>F1</th>
                  <th style={thNum}>Train</th>
                  <th style={thNum}>Inference</th>
                  <th style={thNum}>N pred.</th>
                </tr>
              </thead>
              <tbody>
                {evalSorted.map((m) => (
                  <tr key={m.name}>
                    <td style={td}>
                      <strong>{m.display_name}</strong>
                      {m.error_code !== null && (
                        <div
                          style={{
                            color: "var(--color-danger)",
                            fontSize: 12,
                            marginTop: 2,
                          }}
                        >
                          {m.error_code}: {m.error_message}
                        </div>
                      )}
                    </td>
                    <td style={td}>{m.family_label}</td>
                    <td style={tdNum}>{formatPct(m.accuracy)}</td>
                    <td style={tdNum}>{formatPct(m.precision_macro)}</td>
                    <td style={tdNum}>{formatPct(m.recall_macro)}</td>
                    <td style={tdNum}>{formatPct(m.f1_macro)}</td>
                    <td style={tdNum}>{formatMs(m.train_time_ms_avg)}</td>
                    <td style={tdNum}>{formatMs(m.inference_time_ms_avg)}</td>
                    <td style={tdNum}>{m.n_predictions}</td>
                  </tr>
                ))}
              </tbody>
            </table>

            {/* Per-zone Detection Probability. Главная метрика
                ISO/IEC 18305:2016 для дипломной главы: видно, какой
                метод как обнаруживает каждую конкретную зону. */}
            {allZoneIds.length > 0 && (
              <div style={{ marginTop: "var(--space-4)" }}>
                <h3 style={{ marginBottom: "var(--space-2)" }}>
                  Detection Probability по зонам (ISO/IEC 18305:2016)
                </h3>
                <p
                  style={{
                    fontSize: 13,
                    color: "var(--color-fg-muted)",
                    marginTop: 0,
                  }}
                >
                  DP — вероятность корректного обнаружения зоны (recall на
                  строке confusion matrix). Отвечает на вопрос «находится
                  ли сотрудник в этой зоне?». Зелёный ≥ 90%, оранжевый
                  70-90%, красный &lt; 70%.
                </p>
                <table
                  style={{
                    width: "100%",
                    borderCollapse: "collapse",
                    fontSize: 14,
                  }}
                >
                  <thead>
                    <tr style={{ background: "var(--color-surface-muted)" }}>
                      <th style={th}>Зона</th>
                      {evalSorted.map((m) => (
                        <th key={m.name} style={thNum}>
                          {m.display_name}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {allZoneIds.map((zid) => (
                      <tr key={zid}>
                        <td style={td}>
                          {zoneNameById.get(zid) ?? `zone #${zid}`}
                          <span
                            style={{
                              marginLeft: 6,
                              color: "var(--color-fg-muted)",
                              fontSize: 12,
                            }}
                          >
                            (id {zid})
                          </span>
                        </td>
                        {evalSorted.map((m) => {
                          const idx = m.zone_id_order.indexOf(zid);
                          const dp =
                            idx >= 0
                              ? detectionProbability(m.confusion_matrix, idx)
                              : null;
                          return (
                            <td
                              key={m.name}
                              style={{
                                ...tdNum,
                                background: dpColor(dp),
                                fontWeight: 500,
                              }}
                            >
                              {dp === null ? "—" : formatPct(dp)}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {evalSorted.some((m) => m.confusion_matrix.length > 1) && (
              <details style={{ marginTop: "var(--space-3)" }}>
                <summary style={{ cursor: "pointer", fontWeight: 500 }}>
                  Confusion matrix по методам
                </summary>
                <div
                  style={{
                    display: "grid",
                    gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))",
                    gap: "var(--space-3)",
                    marginTop: "var(--space-3)",
                  }}
                >
                  {evalSorted.map((m) => (
                    <div key={m.name}>
                      <div style={{ fontWeight: 500, marginBottom: 4 }}>
                        {m.display_name}
                      </div>
                      <table style={{ borderCollapse: "collapse", fontSize: 12 }}>
                        <thead>
                          <tr>
                            <th style={cmTh}>true \ pred</th>
                            {m.zone_id_order.map((zid) => (
                              <th key={zid} style={cmTh}>
                                z{zid}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {m.confusion_matrix.map((row, idx) => (
                            <tr key={idx}>
                              <th style={cmTh}>z{m.zone_id_order[idx]}</th>
                              {row.map((cell, cIdx) => (
                                <td
                                  key={cIdx}
                                  style={{
                                    ...cmTd,
                                    background:
                                      idx === cIdx
                                        ? "rgba(56,161,105,0.15)"
                                        : cell > 0
                                          ? "rgba(229,62,62,0.12)"
                                          : "transparent",
                                  }}
                                >
                                  {cell}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ))}
                </div>
              </details>
            )}
          </>
        )}
      </section>

      {/* ─── Side-by-side prediction ─── */}
      <section
        style={{
          marginTop: "var(--space-5)",
          padding: "var(--space-4)",
          background: "var(--color-surface)",
          border: "1px solid var(--color-border)",
          borderRadius: "var(--radius-md)",
        }}
      >
        <h2 style={{ marginTop: 0 }}>Side-by-side: один RSSI-вектор</h2>
        <p style={{ fontSize: 13, color: "var(--color-fg-muted)", marginTop: 0 }}>
          Введите RSSI-вектор как JSON-объект (BSSID → dBm). Каждый метод
          вернёт свою предсказанную зону — видно, где совпадают, где
          расходятся.
        </p>
        <textarea
          value={predictionInput}
          onChange={(e) => setPredictionInput(e.target.value)}
          rows={4}
          spellCheck={false}
          style={{
            width: "100%",
            fontFamily: "monospace",
            fontSize: 13,
            padding: "var(--space-2)",
            border: "1px solid var(--color-border)",
            borderRadius: "var(--radius-sm)",
            resize: "vertical",
          }}
        />
        <div style={{ marginTop: "var(--space-2)", display: "flex", gap: "var(--space-3)", alignItems: "center" }}>
          <button
            type="button"
            onClick={handlePredict}
            disabled={predictMut.isPending}
            style={{
              padding: "var(--space-2) var(--space-4)",
              background: "var(--color-primary)",
              color: "#fff",
              border: "none",
              borderRadius: "var(--radius-sm)",
              cursor: predictMut.isPending ? "wait" : "pointer",
            }}
          >
            {predictMut.isPending ? "Считаю…" : "Предсказать"}
          </button>
          {predictError !== null && (
            <span style={{ color: "var(--color-danger)", fontSize: 13 }}>
              {predictError}
            </span>
          )}
        </div>

        {predictResult !== null && (
          <table
            style={{
              width: "100%",
              marginTop: "var(--space-3)",
              borderCollapse: "collapse",
              fontSize: 14,
            }}
          >
            <thead>
              <tr style={{ background: "var(--color-surface-muted)" }}>
                <th style={th}>Метод</th>
                <th style={th}>Семейство</th>
                <th style={th}>Predicted zone</th>
                <th style={thNum}>Confidence</th>
              </tr>
            </thead>
            <tbody>
              {predictResult.predictions.map((p) => (
                <tr key={p.name}>
                  <td style={td}>
                    <strong>{p.display_name}</strong>
                  </td>
                  <td style={td}>{p.family_label}</td>
                  <td style={td}>
                    {p.error_code !== null ? (
                      <span style={{ color: "var(--color-danger)" }}>
                        {p.error_code}
                      </span>
                    ) : (
                      <>
                        zone #{p.zone_id} ({p.zone_type})
                      </>
                    )}
                  </td>
                  <td style={tdNum}>
                    {p.confidence !== null ? formatPct(p.confidence) : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
};

const th: React.CSSProperties = {
  textAlign: "left",
  padding: "var(--space-2) var(--space-3)",
  borderBottom: "1px solid var(--color-border)",
  fontWeight: 600,
  fontSize: 13,
};
const thNum: React.CSSProperties = { ...th, textAlign: "right" };
const td: React.CSSProperties = {
  padding: "var(--space-2) var(--space-3)",
  borderBottom: "1px solid var(--color-border-muted, #f0f0f0)",
};
const tdNum: React.CSSProperties = { ...td, textAlign: "right", fontVariantNumeric: "tabular-nums" };
const cmTh: React.CSSProperties = {
  padding: "2px 6px",
  border: "1px solid var(--color-border)",
  fontWeight: 500,
  background: "var(--color-surface-muted)",
};
const cmTd: React.CSSProperties = {
  padding: "2px 6px",
  border: "1px solid var(--color-border)",
  textAlign: "center",
  fontVariantNumeric: "tabular-nums",
};
