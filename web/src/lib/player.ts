import { toast } from "sonner";
import { create } from "zustand";
import { type Generation, forgetMediaToken, mediaUrl } from "./api";

export interface Track {
  id: string;
  title: string;
  path: string;
  /** Still being generated, so its length is unknown and it cannot be downloaded yet. */
  live: boolean;
  generation?: Generation;
}
interface PlayerState {
  track: Track | null;
  playing: boolean;
  time: number;
  duration: number;
  preview: string | null;
  previewLoading: boolean;
}

export const usePlayer = create<PlayerState>(() => ({
  track: null,
  playing: false,
  time: 0,
  duration: 0,
  preview: null,
  previewLoading: false,
}));

const audio = new Audio();
const sample = new Audio();
const set = usePlayer.setState;
const get = usePlayer.getState;

audio.ontimeupdate = () => set({ time: audio.currentTime });
audio.onplay = () => set({ playing: true });
audio.onpause = () => set({ playing: false });
audio.onended = () => set({ playing: false });
audio.ondurationchange = () => {
  if (Number.isFinite(audio.duration) && !get().track?.live) set({ duration: audio.duration });
};
audio.onerror = () => {
  if (!get().track) return;
  forgetMediaToken();
  set({ playing: false });
  toast.error("This audio could not be played. Try again.");
};
sample.onplaying = () => set({ previewLoading: false });
sample.onended = () => set({ preview: null });

async function start(element: HTMLAudioElement) {
  try {
    await element.play();
  } catch (error) {
    // Changing tracks interrupts the previous play() call, which is expected.
    if (!(error instanceof DOMException && error.name === "AbortError")) set({ playing: false });
  }
}

export const fromGeneration = (item: Generation): Track => ({
  id: item.id,
  title: item.title,
  path: `/v1/generations/${item.id}/audio`,
  live: false,
  generation: item,
});

export async function play(track: Track, at = 0, autoplay = true) {
  stopPreview();
  set({ track, time: at, duration: track.generation?.duration ?? 0 });
  const url = await mediaUrl(track.path);
  if (get().track?.id !== track.id) return;
  audio.src = url;
  if (at) audio.currentTime = at;
  if (autoplay) await start(audio);
}

/** Swap the live stream for the finished file and keep the listener's place. */
export async function finishLive(jobId: string, item: Generation) {
  const { track, playing } = get();
  if (track?.id !== jobId) return play(fromGeneration(item));
  const ended = audio.ended;
  await play(fromGeneration(item), ended ? 0 : audio.currentTime, playing && !ended);
}

export function toggle() {
  stopPreview();
  if (audio.paused) void start(audio);
  else audio.pause();
}
export function seek(time: number) {
  audio.currentTime = time;
  set({ time });
}
export function close() {
  set({ track: null, playing: false, time: 0, duration: 0 });
  audio.pause();
  audio.removeAttribute("src");
}
export const pause = () => audio.pause();
export const closeIf = (id: string) => get().track?.id === id && close();

export function stopPreview() {
  sample.pause();
  set({ preview: null, previewLoading: false });
}
/** Play a short sample. `load` returns the address, so blends can be generated first. */
export async function preview(id: string, load: () => Promise<string>) {
  if (get().preview === id) return stopPreview();
  audio.pause();
  sample.pause();
  set({ preview: id, previewLoading: true });
  try {
    const url = await load();
    if (get().preview !== id) return;
    sample.src = url;
    await sample.play();
  } catch (error) {
    if (get().preview !== id) return;
    stopPreview();
    toast.error(
      error instanceof DOMException
        ? "The sample is not ready. Wait for the model to load, then try again."
        : (error as Error).message,
    );
  }
}
export const previewVoice = (id: string) =>
  preview(id, () => mediaUrl(`/v1/voices/${id}/preview`));
