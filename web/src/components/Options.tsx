import { Bookmark, RotateCcw, Trash2 } from "lucide-react";
import { Popover } from "radix-ui";
import { useState } from "react";
import { toast } from "sonner";
import { type FileFormat, api } from "@/lib/api";
import { refresh, usePresets, useVoices } from "@/lib/queries";
import { DEFAULTS, useStore } from "@/lib/store";
import { describeVoice } from "@/lib/text";
import { VoiceField } from "./VoiceBrowser";
import { Button, IconButton, Input, Select, Slider } from "./ui";

const FORMATS: { value: FileFormat; label: string }[] = [
  { value: "mp3", label: "MP3, works everywhere" },
  { value: "wav", label: "WAV, for editing" },
  { value: "flac", label: "FLAC, smaller than WAV" },
  { value: "opus", label: "Opus, smallest" },
  { value: "aac", label: "AAC" },
];

function Presets() {
  const { data: presets = [] } = usePresets();
  const { data: voices } = useVoices();
  const { options, setOptions } = useStore();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    try {
      await api("/v1/presets", "POST", { name: name.trim(), settings: options });
      await refresh("presets");
      toast.success(`Saved "${name.trim()}"`);
      setName("");
    } catch (error) {
      toast.error((error as Error).message);
    }
  };
  const remove = async (id: string) => {
    await api(`/v1/presets/${id}`, "DELETE").catch((error) => toast.error(error.message));
    await refresh("presets");
  };
  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild>
        <Button className="h-9 px-3">
          <Bookmark className="size-4" aria-hidden />
          Presets
        </Button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          align="end"
          sideOffset={6}
          className="border-line bg-page z-30 w-80 rounded-xl border p-3 shadow-xl outline-none"
        >
          {presets.length ? (
            <ul className="mb-3 max-h-64 overflow-y-auto">
              {presets.map((preset) => (
                <li key={preset.id} className="hover:bg-panel flex items-center rounded-lg">
                  <button
                    type="button"
                    className="min-w-0 flex-1 px-2.5 py-1.5 text-left"
                    onClick={() => {
                      const { voice, speed, format, paragraph_pause } = preset.settings;
                      setOptions({ voice: voice ?? DEFAULTS.voice, speed, format, paragraph_pause });
                      setOpen(false);
                    }}
                  >
                    <span className="block truncate font-medium">{preset.name}</span>
                    <span className="text-soft block truncate text-sm">
                      {describeVoice(preset.settings.voice ?? DEFAULTS.voice, voices).name},{" "}
                      {preset.settings.speed}x
                    </span>
                  </button>
                  <IconButton label={`Delete ${preset.name}`} onClick={() => remove(preset.id)}>
                    <Trash2 />
                  </IconButton>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-soft px-1 pb-3">
              Save the voice, speed, pause and format you use often.
            </p>
          )}
          <form onSubmit={save} className="flex gap-2">
            <Input
              aria-label="Preset name"
              placeholder="Name these settings"
              maxLength={60}
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="min-w-0"
            />
            <Button type="submit" variant="primary" disabled={!name.trim()}>
              Save
            </Button>
          </form>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}

/** Voice, speed, pause and format. Studio and Batch share the same settings. */
export function OptionsPanel() {
  const { options, setOptions } = useStore();
  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <h2>Voice</h2>
        <Presets />
      </div>
      <VoiceField value={options.voice} onChange={(voice) => setOptions({ voice })} />
      <div>
        <div className="mb-1 flex h-8 items-center justify-between">
          <span className="font-medium">Speed</span>
          <span className="flex items-center gap-1 tabular-nums">
            {options.speed !== DEFAULTS.speed && (
              <IconButton
                label={`Reset to ${DEFAULTS.speed}x`}
                className="size-8"
                onClick={() => setOptions({ speed: DEFAULTS.speed })}
              >
                <RotateCcw className="!size-4" />
              </IconButton>
            )}
            {options.speed.toFixed(2)}x
          </span>
        </div>
        <Slider
          label="Speed"
          valueText={`${options.speed} times`}
          min={0.5}
          max={2}
          step={0.01}
          value={options.speed}
          onChange={(speed) => setOptions({ speed: Math.round(speed * 100) / 100 })}
        />
        <div className="text-soft flex justify-between text-[13px]" aria-hidden>
          <span>Slower</span>
          <span>Faster</span>
        </div>
      </div>
      <div>
        <div className="mb-1 flex h-8 items-center justify-between">
          <span className="font-medium">Pause between paragraphs</span>
          <span className="tabular-nums">{options.paragraph_pause.toFixed(1)}s</span>
        </div>
        <Slider
          label="Pause between paragraphs"
          valueText={`${options.paragraph_pause} seconds`}
          min={0}
          max={3}
          step={0.1}
          value={options.paragraph_pause}
          onChange={(value) => setOptions({ paragraph_pause: Math.round(value * 10) / 10 })}
        />
      </div>
      <div>
        <p className="mb-1.5 font-medium">File type</p>
        <Select
          label="File type"
          value={options.format}
          onChange={(format) => setOptions({ format })}
          options={FORMATS}
        />
      </div>
    </div>
  );
}
