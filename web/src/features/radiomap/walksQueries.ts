import { useQueries, useQuery } from "@tanstack/react-query";

import { walksApi } from "@/api/endpoints/walks";
import { qk } from "@/api/queryKeys";
import type { CalibrationWalk, WalkWithPoints } from "@/api/types";

export const useWalksListQuery = (zoneId?: number) =>
  useQuery<CalibrationWalk[]>({
    queryKey: qk.walks.list(zoneId),
    queryFn: () => walksApi.list(zoneId),
  });

/** Загружает walk + точки для каждого id. Используется в RadiomapCanvas
 *  чтобы нарисовать polygon-периметр зоны. */
export const useWalksWithPointsQueries = (walkIds: number[]) =>
  useQueries({
    queries: walkIds.map((id) => ({
      queryKey: qk.walks.detail(id),
      queryFn: (): Promise<WalkWithPoints> => walksApi.getWithPoints(id),
    })),
  });
