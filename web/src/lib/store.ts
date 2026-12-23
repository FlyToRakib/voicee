import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { FileFormat } from "./api";

export interface Options {
  voice: string;
  speed: number;
  format: FileFormat;
  paragraph_pause: number;
}
export interface BatchItem {
  id: string;
  title: string;
  text: string;
  voice?: string;
  speed?: number;
}
export type Theme = "system" | "light" | "dark";

export const DEFAULTS: Options = {
  voice: "af_heart",
  speed: 1.04,
  format: "mp3",
  paragraph_pause: 0.6,
};
export const newItem = (item: Partial<BatchItem> = {}): BatchItem => ({
  id: crypto.randomUUID?.() ?? String(Math.random()),
  title: "",
  text: "",
  ...item,
});

interface Store {
  text: string;
  options: Options;
  batch: BatchItem[];
  favorites: string[];
  theme: Theme;
  setText: (text: string) => void;
  setOptions: (options: Partial<Options>) => void;
  setBatch: (batch: BatchItem[]) => void;
  toggleFavorite: (id: string) => void;
  setTheme: (theme: Theme) => void;
}

/** Everything here is saved in the browser, so a reload never loses a draft. */
export const useStore = create<Store>()(
  persist(
    (set) => ({
      text: "",
      options: DEFAULTS,
      batch: [newItem(), newItem()],
      favorites: [],
      theme: "system",
      setText: (text) => set({ text }),
      setOptions: (options) => set((s) => ({ options: { ...s.options, ...options } })),
      setBatch: (batch) => set({ batch }),
      toggleFavorite: (id) =>
        set((s) => ({
          favorites: s.favorites.includes(id)
            ? s.favorites.filter((f) => f !== id)
            : [...s.favorites, id],
        })),
      setTheme: (theme) => set({ theme }),
    }),
    { name: "voicee.state", version: 1 },
  ),
);
