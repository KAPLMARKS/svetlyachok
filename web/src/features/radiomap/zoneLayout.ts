export interface ZoneRect {
  x: number;
  y: number;
  w: number;
  h: number;
}

export const VIEW_BOX_W = 1200;
export const VIEW_BOX_H = 800;

export const computeZoneLayout = (
  zoneIds: readonly number[],
): Map<number, ZoneRect> => {
  const layout = new Map<number, ZoneRect>();
  if (zoneIds.length === 0) return layout;
  const cols = Math.ceil(Math.sqrt(zoneIds.length));
  const rows = Math.ceil(zoneIds.length / cols);
  const padding = 24;
  const gap = 16;
  const cellW = (VIEW_BOX_W - padding * 2 - gap * (cols - 1)) / cols;
  const cellH = (VIEW_BOX_H - padding * 2 - gap * (rows - 1)) / rows;
  zoneIds.forEach((id, idx) => {
    const col = idx % cols;
    const row = Math.floor(idx / cols);
    layout.set(id, {
      x: padding + col * (cellW + gap),
      y: padding + row * (cellH + gap),
      w: cellW,
      h: cellH,
    });
  });
  return layout;
};

/**
 * Минимум калибровочных точек на зону для готовности ML-классификации.
 * Совпадает с backend-проверкой `MIN_CALIBRATION_POINTS_PER_ZONE`.
 */
export const MIN_CALIBRATION_POINTS_PER_ZONE = 3;

/**
 * Палитра по типу зоны — используется когда `display_color` не задан.
 */
export const zoneTypeColor: Record<string, string> = {
  workplace: "#1e88e5",
  corridor: "#718096",
  meeting_room: "#38a169",
  outside_office: "#c53030",
};
