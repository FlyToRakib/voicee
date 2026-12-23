import { QueryClient, useQuery } from "@tanstack/react-query";
import { ApiError, api } from "./api";
import type { Engine, Preset, SystemInfo, Voice } from "./api";

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10_000,
      // Only a lost connection is worth retrying. Other errors will not fix themselves.
      retry: (count, error) => error instanceof ApiError && error.status === 0 && count < 2,
    },
  },
});

export const useEngine = () =>
  useQuery({
    queryKey: ["engine"],
    queryFn: async () => (await api<{ data: Engine[] }>("/v1/engines")).data[0]!,
    refetchInterval: (query) =>
      query.state.data?.state === "ready" && !query.state.error ? 10_000 : 1500,
  });

export const useVoices = () =>
  useQuery({
    queryKey: ["voices"],
    queryFn: async () => (await api<{ data: Voice[] }>("/v1/voices")).data,
    staleTime: Infinity,
  });

export const usePresets = () =>
  useQuery({
    queryKey: ["presets"],
    queryFn: async () => (await api<{ data: Preset[] }>("/v1/presets")).data,
  });

export const useSystem = () =>
  useQuery({ queryKey: ["system"], queryFn: () => api<SystemInfo>("/v1/system") });

export const refresh = (...keys: string[]) =>
  Promise.all(keys.map((key) => queryClient.invalidateQueries({ queryKey: [key] })));
