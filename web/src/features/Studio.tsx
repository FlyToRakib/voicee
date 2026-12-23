import { FileUp, Sparkles, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { OptionsPanel } from "@/components/Options";
import { Button, Notice, Progress } from "@/components/ui";
import { type Generation, type Job, api } from "@/lib/api";
import { closeIf, finishLive, pause, play } from "@/lib/player";
import { refresh, useEngine, useVoices } from "@/lib/queries";
import { useStore } from "@/lib/store";
import { clock, describeVoice, estimate, plural, scriptWarning, took } from "@/lib/text";

const SAMPLE =
  "Welcome to Voicee. Type or paste your script here, choose a voice, and press Generate.\n\nEverything runs on your own computer, so your words stay private.";
const MAX = 500_000;
const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** The running job lives outside the page, so switching pages does not lose it. */
let running: Job | null = null;
let runningSince = 0;
let lastSeconds: number | null = null;
let notify = () => {};
const update = (job: Job | null) => {
  if (job?.status !== "running") runningSince = 0;
  else runningSince ||= Date.now();
  running = job;
  notify();
};

async function generate(text: string, options: object) {
  try {
    lastSeconds = null;
    pause();
    const [created] = (await api<{ data: Job[] }>("/v1/jobs", "POST", { input: text, ...options }))
      .data;
    let job = created!;
    update(job);
    const started = Date.now();
    let live = false;
    while (job.status === "queued" || job.status === "running") {
      await wait(250);
      try {
        job = await api<Job>(`/v1/jobs/${job.id}`);
      } catch (error) {
        // The job is saved on the server, so a short disconnect is not a failure.
        if ((error as { status: number }).status === 0) continue;
        throw error;
      }
      update(job);
      // Short scripts finish almost at once. Longer ones start playing early.
      if (!live && job.status === "running" && job.chunks_done && Date.now() - started > 1200) {
        live = true;
        void play({ id: job.id, title: job.title, path: `/v1/jobs/${job.id}/audio`, live: true });
      }
    }
    if (job.status === "completed" && job.generation_id) {
      const item = await api<Generation>(`/v1/generations/${job.generation_id}`);
      lastSeconds = item.generation_seconds;
      await finishLive(job.id, item);
      void refresh("history", "system");
    } else {
      closeIf(job.id);
      if (job.status === "failed") toast.error(job.error ?? "This voiceover could not be made.");
    }
  } catch (error) {
    toast.error((error as Error).message);
  } finally {
    update(null);
  }
}

export function Studio() {
  const { text, setText, options } = useStore();
  const { data: engine } = useEngine();
  const { data: voices } = useVoices();
  const [, render] = useState(0);
  const [cancelling, setCancelling] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  useEffect(() => {
    notify = () => render((n) => n + 1);
    return () => {
      notify = () => {};
    };
  }, []);

  const job = running;
  const ready = engine?.state === "ready";
  const empty = !/[\p{L}\p{N}]/u.test(text);
  const tooLong = text.length > MAX;
  const warning = scriptWarning(text, describeVoice(options.voice, voices).main?.language);
  const start = () => {
    if (!empty && !tooLong && !running) void generate(text, options);
  };
  const cancel = async () => {
    setCancelling(true);
    await api(`/v1/jobs/${job!.id}/cancel`, "POST").catch((e) => toast.error(e.message));
    setCancelling(false);
  };
  const open = async (picked?: File) => {
    if (!picked) return;
    if (picked.size > 4_000_000) return toast.error("That file is too large for a script.");
    const previous = text;
    setText((await picked.text()).replace(/^\ufeff/, ""));
    toast(`Opened ${picked.name}`, {
      action: previous ? { label: "Undo", onClick: () => setText(previous) } : undefined,
    });
  };
  const clear = () => {
    const previous = text;
    setText("");
    toast("Script cleared", { action: { label: "Undo", onClick: () => setText(previous) } });
  };

  return (
    <div className="flex min-h-full flex-1 flex-col lg:min-h-0 lg:flex-row">
      <section className="flex min-h-[22rem] min-w-0 flex-1 flex-col px-4 pt-5 pb-4 sm:px-8">
        <div className="mb-3 flex items-center justify-between gap-2">
          <h1>Studio</h1>
          <div className="flex gap-1">
            <Button variant="ghost" className="px-3" onClick={() => file.current?.click()}>
              <FileUp className="size-[18px]" aria-hidden />
              Open file
            </Button>
            {text && (
              <Button variant="ghost" className="px-3" onClick={clear}>
                <X className="size-[18px]" aria-hidden />
                Clear
              </Button>
            )}
            <input
              ref={file}
              type="file"
              accept=".txt,.md,text/plain,text/markdown"
              aria-label="Open a text file"
              className="hidden"
              onChange={(e) => {
                void open(e.target.files?.[0]);
                e.target.value = "";
              }}
            />
          </div>
        </div>
        <textarea
          aria-label="Script"
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
              e.preventDefault();
              start();
            }
          }}
          placeholder="Type or paste your script here"
          spellCheck
          className="border-line bg-raised focus:border-accent focus:ring-accent/25 min-h-48 w-full flex-1 resize-none rounded-xl border p-5 text-[17px] leading-relaxed outline-none focus:ring-2"
        />
        <div className="text-soft mt-2 flex min-h-8 flex-wrap items-center justify-between gap-x-4">
          {text ? (
            <span className={tooLong ? "text-bad" : ""}>
              {plural(text.length, "character")}
              {tooLong
                ? `. The limit is ${MAX.toLocaleString()}.`
                : `, about ${clock(estimate(text, options.speed, options.paragraph_pause))}`}
            </span>
          ) : (
            <button type="button" onClick={() => setText(SAMPLE)} className="text-accent font-medium">
              Try an example
            </button>
          )}
          <span className="hidden sm:inline">Blank lines add a pause</span>
        </div>
        {warning && <Notice tone="warn">{warning}</Notice>}
      </section>

      <aside
        aria-label="Voice settings"
        className="border-line flex shrink-0 flex-col border-t px-4 py-5 sm:px-8 lg:w-88 lg:border-t-0 lg:border-l lg:px-6"
      >
        <div className="flex-1 lg:min-h-0 lg:overflow-y-auto lg:px-0.5">
          <OptionsPanel />
        </div>
        <div className="pt-6">
          {job ? (
            <div role="status">
              <div className="mb-2 flex justify-between">
                <span>
                  {job.status === "queued"
                    ? ready
                      ? "Waiting to start"
                      : "Waiting for the voice model"
                    : job.progress >= 1
                      ? "Saving the file"
                      : "Generating"}
                  {runningSince > 0 && (
                    <span className="text-soft tabular-nums" aria-hidden>
                      {"  ·  "}
                      {clock((Date.now() - runningSince) / 1000)}
                    </span>
                  )}
                </span>
                <span className="tabular-nums">{Math.round(job.progress * 100)}%</span>
              </div>
              <Progress value={job.progress} label="Voiceover progress" />
              <Button onClick={cancel} busy={cancelling} className="mt-3 h-12 w-full">
                Cancel
              </Button>
            </div>
          ) : (
            <>
              {lastSeconds != null && (
                <p role="status" className="mb-2 text-center">
                  Generated in {took(lastSeconds)}
                </p>
              )}
              <Button
                variant="primary"
                className="h-12 w-full text-base"
                disabled={empty || tooLong}
                onClick={start}
              >
                <Sparkles className="size-5" aria-hidden />
                Generate
              </Button>
              <p className="text-soft mt-2 text-center text-sm">
                {empty ? "Write something first" : "Ctrl + Enter"}
              </p>
            </>
          )}
        </div>
      </aside>
    </div>
  );
}
