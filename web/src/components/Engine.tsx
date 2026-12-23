import { useState } from "react";
import { api } from "@/lib/api";
import { refresh, useEngine } from "@/lib/queries";
import { Button, Notice, Progress, cn } from "./ui";

const shortName = (name: string | null) =>
  (name ?? "").replace(/NVIDIA |GeForce /g, "") || "this computer";

export function EngineStatus() {
  const { data: engine, error } = useEngine();
  const ready = engine?.state === "ready" && !error;
  const label = error
    ? "Not connected"
    : !engine
      ? "Connecting"
      : ready
        ? `Ready on ${shortName(engine.device_name)}`
        : engine.state === "failed"
          ? "Needs attention"
          : "Getting ready";
  return (
    <div className="text-soft flex items-center gap-2 px-3 py-2 text-sm">
      <span
        className={cn(
          "size-2 shrink-0 rounded-full",
          ready ? "bg-good" : error || engine?.state === "failed" ? "bg-bad" : "bg-warn",
        )}
        aria-hidden
      />
      {label}
    </div>
  );
}

export function EngineBanner() {
  const { data: engine, error } = useEngine();
  const [busy, setBusy] = useState(false);
  const wrap = (content: React.ReactNode) => <div className="px-4 pt-4 sm:px-8">{content}</div>;

  if (error)
    return wrap(
      <Notice tone="bad">
        Voicee is not responding. Check that it is still running. This page reconnects by itself.
      </Notice>,
    );
  if (!engine || engine.state === "stopped") return null;
  if (engine.state === "ready")
    return engine.warning ? wrap(<Notice tone="warn">{engine.warning}</Notice>) : null;

  if (engine.state === "failed") {
    const restart = async () => {
      setBusy(true);
      await api(`/v1/engines/${engine.id}/restart`, "POST").catch(() => {});
      await refresh("engine");
      setBusy(false);
    };
    return wrap(
      <Notice tone="bad">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p>
            <strong className="font-semibold">The voice model could not start.</strong>{" "}
            {engine.error}
          </p>
          <Button onClick={restart} busy={busy}>
            Try again
          </Button>
        </div>
      </Notice>,
    );
  }
  if (engine.state === "downloading") {
    const progress = engine.progress ?? 0;
    return wrap(
      <Notice>
        <p className="mb-2">
          Downloading the voice model, {Math.round(progress * 100)}%. This happens only once. You
          can start writing now.
        </p>
        <Progress value={progress} label="Model download" />
      </Notice>,
    );
  }
  return wrap(
    <Notice>
      {engine.state === "restarting"
        ? "The voice model stopped and is restarting. Your work is safe."
        : "Loading the voice model. The first start can take a minute. You can start writing now."}
    </Notice>,
  );
}
