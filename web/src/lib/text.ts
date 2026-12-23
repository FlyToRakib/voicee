import type { Voice } from "./api";

export const clock = (seconds: number) => {
  const total = Math.max(0, Math.floor(seconds));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = String(total % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${s}` : `${m}:${s}`;
};

/** How long something took, such as "2.4 s" or "1 min 5 s". */
export const took = (seconds: number) => {
  if (seconds < 59.95) return `${Math.max(0.1, seconds).toFixed(1)} s`;
  const total = Math.round(seconds);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  return h ? `${h} h ${m} min` : `${m} min ${total % 60} s`;
};

export const bytes = (value: number) => {
  if (value < 1024 ** 2) return `${Math.max(1, Math.round(value / 1024))} KB`;
  if (value < 1024 ** 3) return `${(value / 1024 ** 2).toFixed(1)} MB`;
  return `${(value / 1024 ** 3).toFixed(1)} GB`;
};

export const when = (seconds: number) => {
  const date = new Date(seconds * 1000);
  const today = date.toDateString() === new Date().toDateString();
  return today
    ? `Today, ${date.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}`
    : date.toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" });
};

export const plural = (count: number, one: string, many = `${one}s`) =>
  `${count.toLocaleString()} ${count === 1 ? one : many}`;

/** Rough length, from Kokoro's measured pace. Chinese and Japanese say more per character. */
export function estimate(text: string, speed: number, pause: number) {
  const wide = (text.match(/[\u3040-\u30ff\u4e00-\u9fff]/g) ?? []).length;
  const breaks = (text.trim().match(/\n+/g) ?? []).length;
  return (wide / 4.5 + (text.trim().length - wide) / 18) / speed + breaks * pause;
}

export interface BlendPart {
  id: string;
  weight: number;
}
export const parseVoice = (voice: string): BlendPart[] =>
  voice.split("+").map((part) => {
    const [, id = part, weight] = part.match(/^([\w-]+)(?:\((\d+(?:\.\d+)?)\))?$/) ?? [];
    return { id, weight: weight ? Number(weight) : 1 };
  });
export const blend = (a: string, b: string, share: number) => `${a}(${share})+${b}(${100 - share})`;

export function describeVoice(voice: string, voices: Voice[] = []) {
  const parts = parseVoice(voice).map((p) => ({ ...p, voice: voices.find((v) => v.id === p.id) }));
  const total = parts.reduce((sum, p) => sum + p.weight, 0) || 1;
  const label = (p: (typeof parts)[number]) => p.voice?.name ?? p.id;
  const main = parts.reduce((a, b) => (b.weight > a.weight ? b : a));
  if (parts.length === 1) {
    return {
      name: label(main),
      detail: main.voice ? `${main.voice.language_name}, ${main.voice.gender}` : "",
      main: main.voice,
    };
  }
  return {
    name: parts.map((p) => `${label(p)} ${Math.round((p.weight / total) * 100)}%`).join(" + "),
    detail: `Mixed voice, ${main.voice?.language_name ?? ""}`,
    main: main.voice,
  };
}

/** The model's authors grade each voice from A to F. Plain words are easier to act on. */
export function quality(grade: string | null) {
  if (!grade) return null;
  if (grade.startsWith("A")) return "Best";
  if (grade.startsWith("B")) return "Great";
  if (grade === "C+") return "Good";
  return grade.startsWith("C") ? "Fair" : "Basic";
}

/** Warn when the chosen voice cannot read the script the text is written in. */
export function scriptWarning(text: string, language = "en-US"): string | null {
  const has = (pattern: RegExp) => (text.match(pattern) ?? []).length > 3;
  if (has(/[\u0980-\u09ff]/g)) return "Kokoro cannot read Bangla, so this will not sound right.";
  if (has(/[\u0600-\u06ff\u0590-\u05ff\u0400-\u04ff\uac00-\ud7af\u0e00-\u0e7f]/g))
    return "Kokoro does not support the language of this text.";
  if (has(/[\u0900-\u097f]/g) && language !== "hi") return "This looks like Hindi. Choose a Hindi voice.";
  if (has(/[\u3040-\u30ff]/g) && language !== "ja")
    return "This looks like Japanese. Choose a Japanese voice.";
  if (has(/[\u4e00-\u9fff]/g) && language !== "zh" && language !== "ja")
    return "This looks like Chinese. Choose a Mandarin voice.";
  return null;
}

/** Reads CSV with quotes, line breaks inside quotes, and an optional header row. */
export function parseCsv(source: string) {
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let quoted = false;
  const text = source.replace(/^\ufeff/, "").replace(/\r\n?/g, "\n");
  for (let i = 0; i < text.length; i++) {
    const c = text[i]!;
    if (quoted) {
      if (c === '"' && text[i + 1] === '"') cell += text[i++];
      else if (c === '"') quoted = false;
      else cell += c;
    } else if (c === '"' && !cell) quoted = true;
    else if (c === ",") {
      row.push(cell);
      cell = "";
    } else if (c === "\n") {
      rows.push([...row, cell]);
      row = [];
      cell = "";
    } else cell += c;
  }
  if (cell || row.length) rows.push([...row, cell]);
  const filled = rows.filter((r) => r.some((value) => value.trim()));
  const header = filled[0]?.map((name) => name.trim().toLowerCase()) ?? [];
  const named = header.includes("text");
  const at = (name: string, fallback: number) => (named ? header.indexOf(name) : fallback);
  const width = filled[0]?.length ?? 0;
  const columns = {
    text: at("text", width > 1 ? 1 : 0),
    title: at("title", width > 1 ? 0 : -1),
    voice: at("voice", 2),
    speed: at("speed", 3),
  };
  return filled.slice(named ? 1 : 0).map((r) => {
    const speed = Number(r[columns.speed]?.trim());
    return {
      text: r[columns.text]?.trim() ?? "",
      title: r[columns.title]?.trim() ?? "",
      voice: r[columns.voice]?.trim() || undefined,
      speed: speed > 0 ? speed : undefined,
    };
  });
}
