import { useQuery } from "@tanstack/react-query";
import { Download, FileUp, Pause, Play, Plus, RotateCcw, Trash2 } from "lucide-react";
import { useRef, useState } from "react";
import { toast } from "sonner";
import { OptionsPanel } from "@/components/Options";
import { Button, IconButton, Input, Progress, Textarea, cn } from "@/components/ui";
import { type Generation, type Job, api, download, downloadGeneration } from "@/lib/api";
import { fromGeneration, play, toggle, usePlayer } from "@/lib/player";
import { refresh, useVoices } from "@/lib/queries";
import { type BatchItem, newItem, useStore } from "@/lib/store";
import { describeVoice, parseCsv, plural, when } from "@/lib/text";

const LIMIT = 500;
const active = (job: Job) => job.status === "queued" || job.status === "running";
const WORDS = {
  queued: "Waiting",
  running: "Generating",
  completed: "Ready",
  failed: "Failed",
  cancelled: "Cancelled",
};

function Result({ job }: { job: Job }) {
  const current = usePlayer((s) => !!job.generation_id && s.track?.id === job.generation_id);
  const playing = usePlayer((s) => current && s.playing);
  const listen = async () => {
    if (current) return toggle();
    try {
      await play(fromGeneration(await api<Generation>(`/v1/generations/${job.generation_id}`)));
    } catch (error) {
      toast.error((error as Error).message);
    }
  };
  const retry = async () => {
    await api(`/v1/jobs/${job.id}/retry`, "POST").catch((e) => toast.error(e.message));
    await refresh("batches");
  };
  const deleted = job.status === "completed" && !job.generation_id;
  return (
    <li className="border-line flex items-center gap-2 border-t py-1.5">
      <div className="min-w-0 flex-1">
        <p className="truncate">{job.title}</p>
        {job.error && <p className="text-bad text-sm">{job.error}</p>}
      </div>
      <span className={cn("text-soft text-sm", job.status === "failed" && "text-bad")}>
        {deleted
          ? "Deleted"
          : job.status === "running"
            ? `${Math.round(job.progress * 100)}%`
            : WORDS[job.status]}
      </span>
      {job.generation_id && (
        <>
          <IconButton label={`${playing ? "Pause" : "Play"} ${job.title}`} onClick={listen}>
            {playing ? <Pause /> : <Play />}
          </IconButton>
          <IconButton label={`Download ${job.title}`} onClick={() => downloadGeneration(job.generation_id!)}>
            <Download />
          </IconButton>
        </>
      )}
      {(job.status === "failed" || job.status === "cancelled") && (
        <IconButton label={`Try ${job.title} again`} onClick={retry}>
          <RotateCcw />
        </IconButton>
      )}
    </li>
  );
}

function BatchResult({ jobs }: { jobs: Job[] }) {
  const ordered = [...jobs].reverse();
  const busy = jobs.some(active);
  const done = jobs.filter((j) => j.status === "completed").length;
  const files = jobs.filter((j) => j.generation_id).length;
  const progress = jobs.reduce((sum, j) => sum + (active(j) ? j.progress : 1), 0) / jobs.length;
  const cancel = async () => {
    await Promise.all(jobs.filter(active).map((j) => api(`/v1/jobs/${j.id}/cancel`, "POST"))).catch(
      (e) => toast.error(e.message),
    );
    await refresh("batches");
  };
  return (
    <section className="border-line bg-raised rounded-xl border px-4 pt-3 pb-1">
      <div className="mb-2 flex flex-wrap items-center gap-3">
        <div className="min-w-0 flex-1">
          <h3 className="font-semibold">
            {busy
              ? `${done} of ${jobs.length} ready`
              : done === jobs.length
                ? `${plural(jobs.length, "voiceover")} ready`
                : `${done} of ${jobs.length} finished`}
          </h3>
          <p className="text-soft text-sm">{when(jobs[0]!.created)}</p>
        </div>
        {busy ? (
          <Button onClick={cancel}>Cancel</Button>
        ) : (
          files > 0 && (
            <Button onClick={() => download(`/v1/batches/${jobs[0]!.batch_id}/download`)}>
              <Download className="size-[18px]" aria-hidden />
              Download all
            </Button>
          )
        )}
      </div>
      {busy && (
        <div className="pb-3">
          <Progress value={progress} label="Batch progress" />
        </div>
      )}
      <ul>
        {ordered.map((job) => (
          <Result key={job.id} job={job} />
        ))}
      </ul>
    </section>
  );
}

export function Batch() {
  const { batch, setBatch, options } = useStore();
  const { data: voices } = useVoices();
  const [busy, setBusy] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const results = useRef<HTMLDivElement>(null);
  const { data: jobs = [] } = useQuery({
    queryKey: ["batches"],
    queryFn: async () => (await api<{ data: Job[] }>("/v1/jobs?batches=true")).data,
    refetchInterval: (query) => (query.state.data?.some(active) ? 700 : false),
  });
  const batches = [...Map.groupBy(jobs, (job) => job.batch_id!).values()];
  const filled = batch.filter((item) => item.text.trim());
  const change = (id: string, values: Partial<BatchItem>) =>
    setBatch(batch.map((item) => (item.id === id ? { ...item, ...values } : item)));

  const start = async () => {
    setBusy(true);
    try {
      const items = filled.map(({ title, text, voice, speed }) => ({
        text,
        title: title.trim() || null,
        voice,
        speed,
      }));
      await api("/v1/jobs", "POST", { items, ...options });
      setBatch([newItem(), newItem()]);
      await refresh("batches");
      toast.success(`Started ${plural(items.length, "voiceover")}`, {
        action: { label: "Undo clear", onClick: () => setBatch(batch) },
      });
      results.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) {
      toast.error((error as Error).message);
    }
    setBusy(false);
  };

  const open = async (picked?: File) => {
    if (!picked) return;
    const source = await picked.text();
    const rows = picked.name.toLowerCase().endsWith(".csv")
      ? parseCsv(source)
      : source.split(/\r?\n\s*\r?\n/).map((text) => ({ text: text.replace(/^\ufeff/, "").trim() }));
    const items = rows.filter((row) => row.text).map(newItem);
    if (!items.length) return toast.error("No text was found in that file.");
    const all = [...filled, ...items];
    if (all.length > LIMIT) return toast.error(`A batch can have up to ${LIMIT} items.`);
    setBatch(all);
    toast.success(`Added ${plural(items.length, "item")}`);
  };

  return (
    <div className="flex flex-1 flex-col lg:flex-row">
      <div className="min-w-0 flex-1 px-4 pt-5 pb-10 sm:px-8">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h1>Batch</h1>
          <Button variant="ghost" className="px-3" onClick={() => file.current?.click()}>
            <FileUp className="size-[18px]" aria-hidden />
            Import CSV or text
          </Button>
          <input
            ref={file}
            type="file"
            accept=".csv,.txt,text/csv,text/plain"
            aria-label="Import a file"
            className="hidden"
            onChange={(e) => {
              void open(e.target.files?.[0]);
              e.target.value = "";
            }}
          />
        </div>
        <p className="text-soft mt-1 mb-5 max-w-[65ch]">
          Make many voiceovers at once. Each box becomes its own audio file. A CSV can have the
          columns text, title, voice and speed.
        </p>
        <ol className="space-y-3">
          {batch.map((item, i) => (
            <li key={item.id} className="border-line bg-raised rounded-xl border p-3">
              <div className="mb-2 flex items-center gap-2">
                <span className="text-soft w-6 text-center tabular-nums" aria-hidden>
                  {i + 1}
                </span>
                <Input
                  aria-label={`Title of item ${i + 1}`}
                  placeholder="File name (optional)"
                  maxLength={200}
                  value={item.title}
                  onChange={(e) => change(item.id, { title: e.target.value })}
                />
                {(item.voice || item.speed) && (
                  <button
                    type="button"
                    title="Use the shared settings instead"
                    onClick={() => change(item.id, { voice: undefined, speed: undefined })}
                    className="bg-accent-tint max-w-44 shrink-0 truncate rounded-md px-2 py-1 text-sm"
                  >
                    {[item.voice && describeVoice(item.voice, voices).name, item.speed && `${item.speed}x`]
                      .filter(Boolean)
                      .join(", ")}{" "}
                    ×
                  </button>
                )}
                <IconButton
                  label={`Remove item ${i + 1}`}
                  disabled={batch.length === 1}
                  onClick={() => setBatch(batch.filter((other) => other.id !== item.id))}
                >
                  <Trash2 />
                </IconButton>
              </div>
              <Textarea
                aria-label={`Script of item ${i + 1}`}
                placeholder="Script"
                rows={2}
                value={item.text}
                onChange={(e) => change(item.id, { text: e.target.value })}
              />
            </li>
          ))}
        </ol>
        <Button className="mt-3" disabled={batch.length >= LIMIT} onClick={() => setBatch([...batch, newItem()])}>
          <Plus className="size-[18px]" aria-hidden />
          Add another
        </Button>
        {batches.length > 0 && (
          <div ref={results} className="mt-10 scroll-mt-4">
            <h2 className="mb-3 text-lg">Results</h2>
            <div className="space-y-3">
              {batches.map((group) => (
                <BatchResult key={group[0]!.batch_id} jobs={group} />
              ))}
            </div>
          </div>
        )}
      </div>
      <aside
        aria-label="Voice settings"
        className="border-line shrink-0 border-t px-4 py-5 sm:px-8 lg:w-88 lg:border-t-0 lg:border-l lg:px-6"
      >
        <div className="lg:sticky lg:top-5">
          <OptionsPanel />
          <Button
            variant="primary"
            className="mt-6 h-12 w-full text-base"
            disabled={!filled.length}
            busy={busy}
            onClick={start}
          >
            {filled.length ? `Generate ${plural(filled.length, "voiceover")}` : "Generate"}
          </Button>
          <p className="text-soft mt-2 text-center text-sm">
            {filled.length ? "These settings apply to every item" : "Write at least one script first"}
          </p>
        </div>
      </aside>
    </div>
  );
}
