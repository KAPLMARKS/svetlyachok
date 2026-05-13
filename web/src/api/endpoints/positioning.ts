import { apiClient } from "../client";
import type { EvaluateResponse, PredictAllResponse } from "../types";

export const positioningApi = {
  async predictAll(rssiVector: Record<string, number>): Promise<PredictAllResponse> {
    const { data } = await apiClient.post<PredictAllResponse>(
      "/v1/positioning/predict-all",
      { rssi_vector: rssiVector },
    );
    return data;
  },

  async evaluate(kFolds: number = 5): Promise<EvaluateResponse> {
    const { data } = await apiClient.post<EvaluateResponse>(
      "/v1/positioning/evaluate",
      { k_folds: kFolds },
    );
    return data;
  },
};
