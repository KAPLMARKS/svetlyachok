import { apiClient } from "../client";
import type { CalibrationWalk, WalkWithPoints } from "../types";

export const walksApi = {
  async list(zoneId?: number): Promise<CalibrationWalk[]> {
    const params = zoneId !== undefined ? { zone_id: zoneId } : undefined;
    const { data } = await apiClient.get<CalibrationWalk[]>(
      "/v1/calibration/walks",
      { params },
    );
    return data;
  },

  async getWithPoints(walkId: number): Promise<WalkWithPoints> {
    const { data } = await apiClient.get<WalkWithPoints>(
      `/v1/calibration/walks/${walkId}`,
    );
    return data;
  },
};
