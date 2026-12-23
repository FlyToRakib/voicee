import { useQuery } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { PreviewButton } from "@/components/VoiceBrowser";
import { Button, Confirm, IconButton, Input, Page, Section, Segmented, Select } from "@/components/ui";
import { type SystemInfo, type Word, api, setKey, speak } from "@/lib/api";
import { preview } from "@/lib/player";
import { refresh, useEngine, useSystem } from "@/lib/queries";
import { type Theme, useStore } from "@/lib/store";
import { bytes, plural } from "@/lib/text";

type Device = SystemInfo["settings"]["device"];

function Pronunciation() {
  const { data: words = [] } = useQuery({
    queryKey: ["words"],
    queryFn: async () => (await api<{ data: Word[] }>("/v1/dictionary")).data,
  });
  const voice = useStore((s) => s.options.voice);
  const [term, setTerm] = useState("");
  const [sound, setSound] = useState("");
  const add = async (event: React.FormEvent) => {
    event.preventDefault();
    try {
      await api("/v1/dictionary", "POST", { term, pronunciation: sound });
      setTerm("");
      setSound("");
      await refresh("words");
    } catch (error) {
      toast.error((error as Error).message);
    }
  };
  const remove = async (word: Word) => {
    await api(`/v1/dictionary/${word.id}`, "DELETE").catch((e) => toast.error(e.message));
    await refresh("words");
  };
  const listen = (word: Word) =>
    preview(`word-${word.id}`, async () =>
      URL.createObjectURL(await speak({ voice, input: `${word.term}. This is how ${word.term} sounds.` })),
    );
  return (
    <>
      <form onSubmit={add} className="grid items-end gap-2 sm:grid-cols-[1fr_1fr_auto]">
        <div>
          <label htmlFor="term" className="mb-1.5 block font-medium">
            Word
          </label>
          <Input id="term" placeholder="SQL" maxLength={80} value={term} onChange={(e) => setTerm(e.target.value)} />
        </div>
        <div>
          <label htmlFor="sound" className="mb-1.5 block font-medium">
            Say it like
          </label>
          <Input id="sound" placeholder="sequel" maxLength={160} value={sound} onChange={(e) => setSound(e.target.value)} />
        </div>
        <Button type="submit" disabled={!term.trim() || !sound.trim()}>
          Add
        </Button>
      </form>
      {words.length > 0 && (
        <ul className="mt-4">
          {words.map((word) => (
            <li key={word.id} className="border-line flex items-center gap-3 border-t py-2">
              <PreviewButton id={`word-${word.id}`} name={word.term} onPlay={() => listen(word)} />
              <p className="min-w-0 flex-1 break-words">
                <span className="font-medium">{word.term}</span>
                <span className="text-soft"> sounds like </span>
                {word.pronunciation}
              </p>
              <IconButton label={`Delete ${word.term}`} onClick={() => remove(word)}>
                <Trash2 />
              </IconButton>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

export function SettingsPage() {
  const { theme, setTheme } = useStore();
  const { data: system } = useSystem();
  const { data: engine } = useEngine();
  const [days, setDays] = useState<number | null>(null);
  const save = async (values: object) => {
    try {
      await api("/v1/settings", "PATCH", values);
      await refresh("system", "engine", "history");
      toast.success("Saved");
    } catch (error) {
      toast.error((error as Error).message);
    }
  };
  const locked = (name: string) => system?.locked.includes(name);
  const signedIn = !!localStorage.getItem("voicee.key");
  return (
    <Page title="Settings">
      <Section title="Appearance">
        <Segmented<Theme>
          label="Appearance"
          value={theme}
          onChange={setTheme}
          options={[
            { value: "system", label: "Match my computer" },
            { value: "light", label: "Light" },
            { value: "dark", label: "Dark" },
          ]}
        />
      </Section>
      <Section title="Pronunciation" hint="Teach Voicee names, brands and short forms. This applies to every voiceover and to the API.">
        <Pronunciation />
      </Section>
      {system && (
        <>
          <Section title="Processing" hint="What the voice model runs on. An NVIDIA graphics card is much faster than the processor.">
            <Segmented<Device>
              label="Run the voice model on"
              value={system.settings.device}
              onChange={(device) =>
                locked("device") ? toast.error("This is set by VOICEE_DEVICE on the server.") : save({ device })
              }
              options={[
                { value: "auto", label: "Automatic" },
                { value: "cuda", label: "Graphics card" },
                { value: "cpu", label: "Processor" },
              ]}
            />
            <p className="text-soft mt-2 text-sm">
              {engine?.state === "ready"
                ? `Now using ${engine.device_name === "CPU" ? "the processor" : engine.device_name}.`
                : "The voice model is getting ready."}{" "}
              Changing this restarts the model.
            </p>
          </Section>
          <Section title="History" hint="Old voiceovers can be deleted for you to save space.">
            <Select
              label="Keep voiceovers for"
              className="max-w-64"
              disabled={locked("history_days")}
              value={String(system.settings.history_days)}
              onChange={(value) => (value === "0" ? save({ history_days: 0 }) : setDays(Number(value)))}
              options={[...new Set([0, 7, 30, 90, 365, system.settings.history_days])]
                .sort((a, b) => a - b)
                .map((n) => ({ value: String(n), label: n ? `Keep for ${n} days` : "Keep forever" }))}
            />
            <p className="text-soft mt-2 text-sm">
              {plural(system.generation_count, "voiceover")}, {bytes(system.audio_bytes)}.{" "}
              {bytes(system.free_bytes)} free on this disk.
            </p>
          </Section>
          <Section title="About">
            <p>
              Voicee {system.version}, with {engine?.name}
            </p>
            <p className="text-soft mt-1 text-sm break-all">Files are stored in {system.data_dir}</p>
            {signedIn && (
              <Button
                className="mt-4"
                onClick={() => {
                  setKey("");
                  location.reload();
                }}
              >
                Sign out
              </Button>
            )}
          </Section>
        </>
      )}
      <Confirm
        open={days !== null}
        onOpenChange={(open) => !open && setDays(null)}
        title={`Keep voiceovers for ${days} days?`}
        description={`Voiceovers older than ${days} days will be deleted now, and every day from now on. This cannot be undone.`}
        action="Delete old voiceovers"
        onConfirm={() => save({ history_days: days })}
      />
    </Page>
  );
}
