import { ChevronsUpDown, Heart, Loader2, Play, Search, Square } from "lucide-react";
import { useMemo, useState } from "react";
import { type Voice, speak } from "@/lib/api";
import { preview, previewVoice, usePlayer } from "@/lib/player";
import { useVoices } from "@/lib/queries";
import { useStore } from "@/lib/store";
import { blend, describeVoice, parseVoice, quality } from "@/lib/text";
import { Button, Dialog, IconButton, Input, Segmented, Select, Slider, cn } from "./ui";

type Gender = "all" | "female" | "male";

export function PreviewButton({ id, onPlay, name }: { id: string; onPlay: () => void; name: string }) {
  const active = usePlayer((s) => s.preview === id);
  const loading = usePlayer((s) => s.preview === id && s.previewLoading);
  return (
    <button
      type="button"
      onClick={onPlay}
      aria-label={active ? `Stop ${name}` : `Hear ${name}`}
      className={cn(
        "grid size-10 shrink-0 place-items-center rounded-full transition-colors",
        active ? "bg-accent text-on-accent" : "bg-accent-tint text-accent hover:bg-accent hover:text-on-accent",
      )}
    >
      {loading ? (
        <Loader2 className="size-4 animate-spin" />
      ) : active ? (
        <Square className="size-3.5 fill-current" />
      ) : (
        <Play className="ml-0.5 size-4 fill-current" />
      )}
    </button>
  );
}

function VoiceCard({ voice, selected, onSelect }: { voice: Voice; selected: boolean; onSelect: () => void }) {
  const favorite = useStore((s) => s.favorites.includes(voice.id));
  const toggleFavorite = useStore((s) => s.toggleFavorite);
  const level = quality(voice.grade);
  return (
    <li
      className={cn(
        "flex items-center gap-1 rounded-xl border p-2",
        selected ? "border-accent bg-accent-tint/60" : "border-line bg-raised",
      )}
    >
      <PreviewButton id={voice.id} name={voice.name} onPlay={() => previewVoice(voice.id)} />
      <button
        type="button"
        onClick={onSelect}
        aria-pressed={selected}
        aria-label={`Use ${voice.name}, ${voice.language_name}, ${voice.gender}`}
        className="min-w-0 flex-1 rounded-lg px-2 py-0.5 text-left"
      >
        <span className="flex items-baseline gap-2">
          <span className="truncate font-medium">{voice.name}</span>
          {level && (
            <span className={cn("text-xs", level === "Best" || level === "Great" ? "text-good font-medium" : "text-soft")}>
              {level}
            </span>
          )}
        </span>
        <span className="text-soft block truncate text-sm">
          {voice.language_name}, {voice.gender}
        </span>
      </button>
      <IconButton
        label={favorite ? "Remove from favorites" : "Add to favorites"}
        aria-pressed={favorite}
        onClick={() => toggleFavorite(voice.id)}
        className="size-9"
      >
        <Heart className={cn(favorite && "fill-accent text-accent")} />
      </IconButton>
    </li>
  );
}

function VoiceList({ value, onSelect }: { value: string; onSelect: (id: string) => void }) {
  const { data: voices = [], isLoading } = useVoices();
  const favorites = useStore((s) => s.favorites);
  const [search, setSearch] = useState("");
  const [language, setLanguage] = useState("all");
  const [gender, setGender] = useState<Gender>("all");
  const [onlyFavorites, setOnlyFavorites] = useState(false);

  const languages = useMemo(
    () => [...new Map(voices.map((v) => [v.language, v.language_name]))],
    [voices],
  );
  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = voices.filter(
    (v) =>
      (language === "all" || v.language === language) &&
      (gender === "all" || v.gender === gender) &&
      (!onlyFavorites || favorites.includes(v.id)) &&
      words.every((w) => `${v.name} ${v.id} ${v.language_name}`.toLowerCase().includes(w)),
  );
  return (
    <>
      <div className="mb-4 flex flex-wrap gap-2">
        <div className="relative min-w-44 flex-1">
          <Search className="text-soft absolute top-3 left-3 size-4" aria-hidden />
          <Input
            type="search"
            aria-label="Search voices"
            placeholder="Search voices"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="pl-9"
          />
        </div>
        <Select
          label="Language"
          value={language}
          onChange={setLanguage}
          className="w-52"
          options={[
            { value: "all", label: "All languages" },
            ...languages.map(([id, name]) => ({ value: id, label: name })),
          ]}
        />
        <Segmented<Gender>
          label="Gender"
          value={gender}
          onChange={setGender}
          options={[
            { value: "all", label: "All" },
            { value: "female", label: "Female" },
            { value: "male", label: "Male" },
          ]}
        />
        <Button aria-pressed={onlyFavorites} onClick={() => setOnlyFavorites(!onlyFavorites)}>
          <Heart className={cn("size-4", onlyFavorites && "fill-accent text-accent")} aria-hidden />
          Favorites
        </Button>
      </div>
      {!isLoading && !shown.length && (
        <p className="text-soft py-10 text-center">
          {onlyFavorites && !favorites.length
            ? "No favorites yet. Use the heart next to a voice to save it here."
            : "No voices match. Try a different search or filter."}
        </p>
      )}
      <ul className="grid gap-2 sm:grid-cols-2">
        {shown.map((voice) => (
          <VoiceCard key={voice.id} voice={voice} selected={voice.id === value} onSelect={() => onSelect(voice.id)} />
        ))}
      </ul>
    </>
  );
}

const SAMPLE = "Hi there. This is how the mixed voice sounds when it reads your script.";

function VoiceMixer({ value, onSelect }: { value: string; onSelect: (id: string) => void }) {
  const { data: voices = [] } = useVoices();
  const current = parseVoice(value);
  const total = current.reduce((sum, p) => sum + p.weight, 0) || 1;
  const [first, setFirst] = useState(current[0]?.id ?? "af_heart");
  const [second, setSecond] = useState(
    current[1]?.id ?? (current[0]?.id === "af_bella" ? "af_heart" : "af_bella"),
  );
  const [share, setShare] = useState(
    current.length > 1 ? Math.round((current[0]!.weight / total) * 100) : 50,
  );
  const mixed = blend(first, second, share);
  const options = voices.map((v) => ({ value: v.id, label: `${v.name} (${v.language_name}, ${v.gender})` }));
  const name = (id: string) => voices.find((v) => v.id === id)?.name ?? id;
  const listen = () =>
    preview(mixed, async () => {
      return URL.createObjectURL(await speak({ voice: mixed, input: SAMPLE }));
    });
  return (
    <div className="mx-auto max-w-xl py-2">
      <p className="text-soft mb-5">
        Combine two voices to make a new one. Voices from the same language work best.
      </p>
      <div className="grid gap-4 sm:grid-cols-2">
        <Select label="First voice" value={first} onChange={setFirst} options={options} />
        <Select label="Second voice" value={second} onChange={setSecond} options={options} />
      </div>
      <div className="mt-6 mb-1 flex justify-between font-medium">
        <span>
          {name(first)} {share}%
        </span>
        <span>
          {name(second)} {100 - share}%
        </span>
      </div>
      <Slider
        label={`Share of ${name(first)}`}
        valueText={`${share}%`}
        min={5}
        max={95}
        step={5}
        value={100 - share}
        onChange={(v) => setShare(100 - v)}
      />
      {first === second && <p className="text-warn mt-3">Choose two different voices to mix.</p>}
      <div className="mt-7 flex items-center gap-3">
        <PreviewButton id={mixed} name="the mixed voice" onPlay={listen} />
        <span className="text-soft flex-1">Hear the mix</span>
        <Button variant="primary" disabled={first === second} onClick={() => onSelect(mixed)}>
          Use this mix
        </Button>
      </div>
    </div>
  );
}

export function VoiceBrowser({ value, onSelect }: { value: string; onSelect: (id: string) => void }) {
  const [tab, setTab] = useState<"list" | "mix">(value.includes("+") ? "mix" : "list");
  return (
    <>
      <Segmented
        label="Voice type"
        value={tab}
        onChange={setTab}
        className="mb-4"
        options={[
          { value: "list", label: "All voices" },
          { value: "mix", label: "Mix two voices" },
        ]}
      />
      {tab === "list" ? (
        <VoiceList value={value} onSelect={onSelect} />
      ) : (
        <VoiceMixer value={value} onSelect={onSelect} />
      )}
    </>
  );
}

/** Shows the chosen voice, and opens the full list to change it. */
export function VoiceField({ value, onChange }: { value: string; onChange: (id: string) => void }) {
  const { data: voices } = useVoices();
  const [open, setOpen] = useState(false);
  const { name, detail } = describeVoice(value, voices);
  return (
    <>
      <div className="border-line bg-raised flex items-center gap-1 rounded-xl border p-2">
        {!value.includes("+") && (
          <PreviewButton id={value} name={name} onPlay={() => previewVoice(value)} />
        )}
        <button
          type="button"
          onClick={() => setOpen(true)}
          aria-label={`Change voice. Current voice: ${name}`}
          className="flex min-w-0 flex-1 items-center gap-2 rounded-lg px-2 py-0.5 text-left"
        >
          <span className="min-w-0 flex-1">
            <span className="block truncate font-medium">{name}</span>
            <span className="text-soft block truncate text-sm">{detail}</span>
          </span>
          <ChevronsUpDown className="text-soft size-4 shrink-0" aria-hidden />
        </button>
      </div>
      <Dialog open={open} onOpenChange={setOpen} title="Choose a voice" className="h-[88dvh] max-w-3xl">
        <VoiceBrowser
          value={value}
          onSelect={(id) => {
            onChange(id);
            setOpen(false);
          }}
        />
      </Dialog>
    </>
  );
}
