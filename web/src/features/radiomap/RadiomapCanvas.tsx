import { useMemo } from "react";

import type { FingerprintResponse, WalkWithPoints, ZoneResponse } from "@/api/types";

import {
  VIEW_BOX_H,
  VIEW_BOX_W,
  type ZoneRect,
  computeZoneLayout,
  zoneTypeColor,
} from "./zoneLayout";

interface Props {
  zones: ZoneResponse[];
  points: FingerprintResponse[];
  walks?: WalkWithPoints[];
  onPointClick?: (pointId: number) => void;
}

/** Строит SVG-path для polygon-перимтра зоны из её walk-точек.
 *
 * Точки приходят в координатной системе walk'а (метры от точки старта).
 * Скейлим в bbox прямоугольника зоны (rect) с paddings, сохраняя соотношение
 * сторон. Возвращает строку path вида "M x1,y1 L x2,y2 L ... Z".
 *
 * Если точек < 3 — polygon рисовать бессмысленно, возвращаем null. */
const polygonPath = (
  rect: ZoneRect,
  points: { x_rel: number; y_rel: number }[],
): string | null => {
  if (points.length < 3) return null;
  const xs = points.map((p) => p.x_rel);
  const ys = points.map((p) => p.y_rel);
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);
  const minY = Math.min(...ys);
  const maxY = Math.max(...ys);
  const wRange = Math.max(maxX - minX, 0.1);
  const hRange = Math.max(maxY - minY, 0.1);
  const padding = Math.min(rect.w, rect.h) * 0.1;
  const innerW = rect.w - padding * 2;
  const innerH = rect.h - padding * 2;
  // Сохраняем aspect ratio: единый scale, центрируем по короткой оси.
  const scale = Math.min(innerW / wRange, innerH / hRange);
  const offsetX = (rect.w - wRange * scale) / 2;
  // y_rel: магнитный север, в SVG ось y направлена вниз — инвертируем.
  const offsetY = (rect.h - hRange * scale) / 2;
  const toSvg = (p: { x_rel: number; y_rel: number }) => ({
    x: rect.x + offsetX + (p.x_rel - minX) * scale,
    y: rect.y + offsetY + (maxY - p.y_rel) * scale,
  });
  const segments = points.map(toSvg).map((p, i) => `${i === 0 ? "M" : "L"}${p.x.toFixed(1)},${p.y.toFixed(1)}`);
  return `${segments.join(" ")} Z`;
};

const colorFor = (zone: ZoneResponse): string => {
  if (zone.display_color !== null) return zone.display_color;
  return zoneTypeColor[zone.type] ?? "#1e88e5";
};

const jitter = (rect: ZoneRect, idx: number, total: number): { dx: number; dy: number } => {
  // Детерминированная сетка внутри прямоугольника, размер сетки = ceil(sqrt(N)).
  const cells = Math.max(1, Math.ceil(Math.sqrt(total)));
  const inset = Math.min(rect.w, rect.h) * 0.12;
  const cellW = (rect.w - inset * 2) / cells;
  const cellH = (rect.h - inset * 2) / cells;
  const col = idx % cells;
  const row = Math.floor(idx / cells);
  return {
    dx: inset + col * cellW + cellW / 2,
    dy: inset + row * cellH + cellH / 2,
  };
};

export const RadiomapCanvas = ({
  zones,
  points,
  walks,
  onPointClick,
}: Props): JSX.Element => {
  const sortedZones = useMemo(
    () => [...zones].sort((a, b) => a.id - b.id),
    [zones],
  );
  const layout = useMemo(
    () => computeZoneLayout(sortedZones.map((z) => z.id)),
    [sortedZones],
  );

  // Группируем walks по zone_id; для каждой зоны берём самый свежий walk
  // с ≥ 3 точками (только такой имеет смысл рисовать как polygon).
  const walkByZone = useMemo(() => {
    const map = new Map<number, WalkWithPoints>();
    for (const w of walks ?? []) {
      if (w.points.length < 3) continue;
      const existing = map.get(w.walk.zone_id);
      if (
        existing === undefined ||
        new Date(w.walk.started_at).getTime() >
          new Date(existing.walk.started_at).getTime()
      ) {
        map.set(w.walk.zone_id, w);
      }
    }
    return map;
  }, [walks]);

  // Старые калибровочные точки (без PDR-координат). Точки walk'а
  // отрисованы отдельным слоем выше — здесь их пропускаем, иначе будут
  // нарисованы дважды (jitter + реальная координата).
  const byZone = new Map<number, FingerprintResponse[]>();
  for (const p of points) {
    if (p.zone_id === null) continue;
    if (walkByZone.has(p.zone_id)) continue;
    const arr = byZone.get(p.zone_id) ?? [];
    arr.push(p);
    byZone.set(p.zone_id, arr);
  }

  return (
    <svg
      viewBox={`0 0 ${VIEW_BOX_W} ${VIEW_BOX_H}`}
      preserveAspectRatio="xMidYMid meet"
      style={{
        width: "100%",
        height: "auto",
        background: "var(--color-surface)",
        border: "1px solid var(--color-border)",
        borderRadius: "var(--radius-md)",
      }}
    >
      {sortedZones.map((zone) => {
        const rect = layout.get(zone.id);
        if (!rect) return null;
        const color = colorFor(zone);
        const walk = walkByZone.get(zone.id);
        const path = walk ? polygonPath(rect, walk.points) : null;
        return (
          <g key={zone.id}>
            <rect
              x={rect.x}
              y={rect.y}
              width={rect.w}
              height={rect.h}
              fill={color}
              fillOpacity={path !== null ? 0.04 : 0.12}
              stroke={color}
              strokeWidth={2}
              strokeDasharray={path !== null ? "4 4" : undefined}
              rx={8}
            />
            <text
              x={rect.x + 12}
              y={rect.y + 24}
              fontFamily="system-ui"
              fontSize={14}
              fill={color}
              fontWeight={600}
            >
              {zone.name}
              {path !== null && (
                <tspan
                  fill="var(--color-fg-muted)"
                  fontWeight={400}
                  dx={6}
                  fontSize={12}
                >
                  · PDR walk
                </tspan>
              )}
            </text>
            {path !== null && (
              <path
                d={path}
                fill={color}
                fillOpacity={0.20}
                stroke={color}
                strokeWidth={2}
                strokeLinejoin="round"
              />
            )}
          </g>
        );
      })}

      {/* Точки walk'а — поверх polygon, для отладки положений. */}
      {Array.from(walkByZone.entries()).flatMap(([zoneId, w]) => {
        const rect = layout.get(zoneId);
        if (!rect) return [];
        const zone = sortedZones.find((z) => z.id === zoneId);
        const color = zone !== undefined ? colorFor(zone) : "#1e88e5";
        const xs = w.points.map((p) => p.x_rel);
        const ys = w.points.map((p) => p.y_rel);
        const minX = Math.min(...xs);
        const maxX = Math.max(...xs);
        const minY = Math.min(...ys);
        const maxY = Math.max(...ys);
        const wRange = Math.max(maxX - minX, 0.1);
        const hRange = Math.max(maxY - minY, 0.1);
        const padding = Math.min(rect.w, rect.h) * 0.1;
        const scale = Math.min(
          (rect.w - padding * 2) / wRange,
          (rect.h - padding * 2) / hRange,
        );
        const offsetX = (rect.w - wRange * scale) / 2;
        const offsetY = (rect.h - hRange * scale) / 2;
        return w.points.map((p, idx) => (
          <circle
            key={`walk-${p.id}`}
            cx={rect.x + offsetX + (p.x_rel - minX) * scale}
            cy={rect.y + offsetY + (maxY - p.y_rel) * scale}
            r={5}
            fill="#fff"
            stroke={color}
            strokeWidth={2}
            style={{ cursor: onPointClick ? "pointer" : "default" }}
            onClick={() => onPointClick?.(p.id)}
          >
            <title>
              {`#${p.id}\nx=${p.x_rel.toFixed(2)}m, y=${p.y_rel.toFixed(2)}m\n${p.captured_at}\nseq=${idx + 1}`}
            </title>
          </circle>
        ));
      })}

      {Array.from(byZone.entries()).flatMap(([zoneId, zonePoints]) => {
        const rect = layout.get(zoneId);
        if (!rect) return [];
        const zone = sortedZones.find((z) => z.id === zoneId);
        const color = zone !== undefined ? colorFor(zone) : "#1e88e5";
        return zonePoints.map((p, idx) => {
          const { dx, dy } = jitter(rect, idx, zonePoints.length);
          return (
            <circle
              key={p.id}
              cx={rect.x + dx}
              cy={rect.y + dy}
              r={8}
              fill={color}
              stroke="#ffffff"
              strokeWidth={2}
              style={{ cursor: onPointClick ? "pointer" : "default" }}
              onClick={() => onPointClick?.(p.id)}
            >
              <title>
                {`#${p.id}\n${p.captured_at}\n` +
                  `samples=${p.sample_count}, BSSID=${Object.keys(p.rssi_vector).length}`}
              </title>
            </circle>
          );
        });
      })}
    </svg>
  );
};
