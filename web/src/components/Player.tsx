import { Download, Pause, Play, X } from "lucide-react";
import { downloadGeneration } from "@/lib/api";
import { close, seek, toggle, usePlayer } from "@/lib/player";
import { clock } from "@/lib/text";
import { Button, IconButton } from "./ui";

function Waveform({ peaks, progress }: { peaks: number[]; progress: number }) {
  // Half the detail reads better at this size.
  const bars = peaks.filter((_, i) => i % 2 === 0);
  return (
    <svg
      viewBox={`0 0 ${bars.length} 40`}
      preserveAspectRatio="none"
      className="absolute inset-0 size-full"
      aria-hidden
    >
      {bars.map((peak, i) => {
        const height = Math.max(2, peak * 38);
        return (
          <rect
            key={i}
            x={i + 0.18}
            y={20 - height / 2}
            width={0.64}
            height={height}
            className={(i + 0.5) / bars.length <= progress ? "fill-accent" : "fill-soft/35"}
          />
        );
      })}
    </svg>
  );
}

export function Player() {
  const { track, playing, time, duration } = usePlayer();
  if (!track) return null;
  const length = duration || 0;
  return (
    <section
      aria-label="Player"
      className="border-line bg-raised flex shrink-0 flex-wrap items-center gap-x-4 gap-y-1 border-t px-3 py-2.5 sm:flex-nowrap sm:px-5"
    >
      <button
        type="button"
        onClick={toggle}
        aria-label={playing ? "Pause" : "Play"}
        className="bg-accent text-on-accent hover:bg-accent-strong grid size-11 shrink-0 place-items-center rounded-full"
      >
        {playing ? <Pause className="size-5 fill-current" /> : <Play className="ml-0.5 size-5 fill-current" />}
      </button>
      <p className="min-w-0 flex-1 truncate font-medium sm:w-48 sm:flex-none" title={track.title}>
        {track.title}
      </p>
      <div className="relative order-last h-10 w-full focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-accent sm:order-none sm:w-auto sm:flex-1">
        {track.live ? (
          <p className="text-soft flex h-full items-center" role="status">
            Playing while the rest is generated
          </p>
        ) : (
          <>
            <Waveform peaks={track.generation?.peaks ?? []} progress={length ? time / length : 0} />
            <input
              type="range"
              min={0}
              max={length || 1}
              step={0.1}
              value={Math.min(time, length)}
              onChange={(e) => seek(Number(e.target.value))}
              aria-label="Position"
              aria-valuetext={`${clock(time)} of ${clock(length)}`}
              className="absolute inset-0 size-full cursor-pointer opacity-0"
            />
          </>
        )}
      </div>
      <p className="text-soft text-sm whitespace-nowrap tabular-nums">
        {clock(time)}
        {!track.live && ` / ${clock(length)}`}
      </p>
      <Button
        disabled={track.live}
        onClick={() => downloadGeneration(track.id)}
        aria-label="Download"
        className="px-3 sm:px-4"
      >
        <Download className="size-[18px]" aria-hidden />
        <span className="hidden sm:inline">Download</span>
      </Button>
      <IconButton label="Close player" onClick={close} className="-ml-2">
        <X />
      </IconButton>
    </section>
  );
}
