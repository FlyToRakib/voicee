import type { components } from "./schema";

type S = components["schemas"];
export type Voice = S["Voice"];
export type Engine = S["EngineInfo"];
export type Job = S["Job"];
export type Generation = S["Generation"];
export type Preset = S["Preset"];
export type Word = S["Word"];
export type ApiKey = S["ApiKey"];
export type NewApiKey = S["NewApiKey"];
export type SystemInfo = S["SystemInfo"];
export type FileFormat = Generation["format"];

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string,
  ) {
    super(message);
  }
}

const KEY = "voicee.key";
let key = localStorage.getItem(KEY) ?? "";
let onUnauthorized = () => {};

export const setUnauthorizedHandler = (handler: () => void) => (onUnauthorized = handler);
export function setKey(value: string) {
  key = value;
  if (value) localStorage.setItem(KEY, value);
  else localStorage.removeItem(KEY);
  mediaToken = null;
}

async function request(path: string, method: string, body?: unknown): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers: {
        ...(key && { Authorization: `Bearer ${key}` }),
        ...(body !== undefined && { "Content-Type": "application/json" }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("Voicee is not responding. Check that it is still running.", 0, "offline");
  }
  if (!response.ok) {
    const error = (await response.json().catch(() => null))?.error;
    if (response.status === 401) onUnauthorized();
    throw new ApiError(
      error?.message ?? "Something went wrong. Try again.",
      response.status,
      error?.code ?? "unknown",
    );
  }
  return response;
}

export async function api<T = void>(path: string, method = "GET", body?: unknown): Promise<T> {
  const response = await request(path, method, body);
  return response.status === 204 ? (undefined as T) : response.json();
}

export const speak = async (body: { voice: string; input: string; speed?: number }) =>
  (await request("/v1/audio/speech", "POST", body)).blob();

// Audio players and WebSockets cannot send headers, so they use short-lived tokens.
let mediaToken: { value: string; expires: number } | null = null;

export async function mediaUrl(path: string): Promise<string> {
  if (!key) return path;
  if (!mediaToken || mediaToken.expires < Date.now() + 300_000) {
    const { token, expires_in } = await api<S["Token"]>("/v1/realtime/tokens", "POST", {
      scope: "media",
    });
    mediaToken = { value: token, expires: Date.now() + expires_in * 1000 };
  }
  return `${path}${path.includes("?") ? "&" : "?"}token=${mediaToken.value}`;
}
export const forgetMediaToken = () => (mediaToken = null);

export async function realtimeUrl(): Promise<string> {
  const base = `${location.origin.replace("http", "ws")}/v1/realtime/speech`;
  if (!key) return base;
  const { token } = await api<S["Token"]>("/v1/realtime/tokens", "POST", { scope: "realtime" });
  return `${base}?token=${token}`;
}

export async function download(path: string) {
  const link = document.createElement("a");
  link.href = await mediaUrl(path);
  link.download = "";
  link.click();
}
export const downloadGeneration = (id: string) =>
  download(`/v1/generations/${id}/audio?download=true`);
