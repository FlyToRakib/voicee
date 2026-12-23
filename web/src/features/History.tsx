import { useInfiniteQuery } from "@tanstack/react-query";
import { Download, Pause, FilePen, Play, Search, TextCursorInput, Trash2 } from "lucide-react";
import { useDeferredValue, useState } from "react";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import { Button, Confirm, Dialog, Empty, IconButton, Input, Page } from "@/components/ui";
import { type Generation, api, downloadGeneration } from "@/lib/api";
import { closeIf, fromGeneration, play, toggle, usePlayer } from "@/lib/player";
import { refresh, useVoices } from "@/lib/queries";
import { useStore } from "@/lib/store";
import { bytes, clock, describeVoice, plural, took, when } from "@/lib/text";

const SIZE = 30;

function Item({
  item,
  onRename,
  onDelete,
}: {
  item: Generation;
  onRename: () => void;
  onDelete: () => void;
}) {
  const { data: voices } = useVoices();
  const { setText, setOptions } = useStore();
  const current = usePlayer((s) => s.track?.id === item.id);
  const playing = usePlayer((s) => s.track?.id === item.id && s.playing);
  const navigate = useNavigate();
  const reuse = () => {
    const { voice, speed, format, paragraph_pause } = item.settings;
    const previous = useStore.getState().text;
    setText(item.text);
    setOptions({ voice, speed, format, paragraph_pause });
    navigate("/");
    toast("Script and settings are back in Studio", {
      action:
        previous && previous !== item.text
          ? { label: "Undo", onClick: () => setText(previous) }
          : undefined,
    });
  };
  return (
    <li className="border-line flex flex-wrap items-center gap-x-3 gap-y-1 border-b py-3 sm:flex-nowrap">
      <button
        type="button"
        onClick={() => (current ? toggle() : play(fromGeneration(item)))}
        aria-label={`${playing ? "Pause" : "Play"} ${item.title}`}
        className="bg-accent-tint text-accent hover:bg-accent hover:text-on-accent grid size-10 shrink-0 place-items-center rounded-full transition-colors"
      >
        {playing ? <Pause className="size-4 fill-current" /> : <Play className="ml-0.5 size-4 fill-current" />}
      </button>
      <div className="min-w-0 flex-1 basis-[70%] sm:basis-0">
        <p className="truncate font-medium" title={item.title}>
          {item.title}
        </p>
        <p className="text-soft truncate text-sm">
          {[
            describeVoice(item.voice, voices).name,
            `${item.settings.speed}x`,
            `${clock(item.duration)} audio`,
            ...(item.generation_seconds == null ? [] : [`made in ${took(item.generation_seconds)}`]),
            `${item.format.toUpperCase()}, ${bytes(item.size)}`,
            when(item.created),
          ].join("  ·  ")}
        </p>
      </div>
      <div className="ml-auto flex">
        <IconButton label="Edit in Studio" onClick={reuse}>
          <FilePen />
        </IconButton>
        <IconButton label="Rename" onClick={onRename}>
          <TextCursorInput />
        </IconButton>
        <IconButton label="Download" onClick={() => downloadGeneration(item.id)}>
          <Download />
        </IconButton>
        <IconButton label="Delete" onClick={onDelete}>
          <Trash2 />
        </IconButton>
      </div>
    </li>
  );
}

export function History() {
  const [search, setSearch] = useState("");
  const query = useDeferredValue(search.trim());
  const [renaming, setRenaming] = useState<Generation | null>(null);
  const [title, setTitle] = useState("");
  const [deleting, setDeleting] = useState<Generation | null>(null);
  const navigate = useNavigate();
  const { data, isLoading, error, hasNextPage, fetchNextPage, isFetchingNextPage } =
    useInfiniteQuery({
      queryKey: ["history", query],
      initialPageParam: 0,
      queryFn: ({ pageParam }) =>
        api<{ data: Generation[]; total: number }>(
          `/v1/generations?limit=${SIZE}&offset=${pageParam}&search=${encodeURIComponent(query)}`,
        ),
      getNextPageParam: (last, pages) =>
        pages.length * SIZE < last.total ? pages.length * SIZE : undefined,
      placeholderData: (previous) => previous,
    });
  const items = data?.pages.flatMap((page) => page.data) ?? [];
  const total = data?.pages[0]?.total ?? 0;

  const rename = async (event: React.FormEvent) => {
    event.preventDefault();
    try {
      await api(`/v1/generations/${renaming!.id}`, "PATCH", { title: title.trim() });
      setRenaming(null);
      await refresh("history");
    } catch (problem) {
      toast.error((problem as Error).message);
    }
  };
  const remove = async (item: Generation) => {
    try {
      closeIf(item.id);
      await api(`/v1/generations/${item.id}`, "DELETE");
      await refresh("history", "system");
      toast.success("Voiceover deleted");
    } catch (problem) {
      toast.error((problem as Error).message);
    }
  };

  return (
    <Page title="History" intro="Every voiceover you make is kept here.">
      {(total > 0 || query) && (
        <div className="relative mb-3">
          <Search className="text-soft absolute top-3 left-3 size-4" aria-hidden />
          <Input
            type="search"
            aria-label="Search history"
            placeholder="Search by title, script or voice"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="pl-9"
          />
        </div>
      )}
      {error && !items.length ? (
        <p className="text-bad py-10 text-center">{error.message}</p>
      ) : isLoading ? (
        <p className="text-soft py-10 text-center">Loading</p>
      ) : !items.length ? (
        query ? (
          <p className="text-soft py-10 text-center">Nothing matches "{query}".</p>
        ) : (
          <Empty
            title="No voiceovers yet"
            action={
              <Button variant="primary" onClick={() => navigate("/")}>
                Open Studio
              </Button>
            }
          >
            Make your first one in Studio. You can play, download or edit it again from here.
          </Empty>
        )
      ) : (
        <>
          <p className="text-soft text-sm">{plural(total, "voiceover")}</p>
          <ul>
            {items.map((item) => (
              <Item
                key={item.id}
                item={item}
                onRename={() => {
                  setTitle(item.title);
                  setRenaming(item);
                }}
                onDelete={() => setDeleting(item)}
              />
            ))}
          </ul>
          {hasNextPage && (
            <Button onClick={() => fetchNextPage()} busy={isFetchingNextPage} className="mx-auto mt-5 flex">
              Show more
            </Button>
          )}
        </>
      )}
      <Dialog open={!!renaming} onOpenChange={(open) => !open && setRenaming(null)} title="Rename voiceover">
        <form onSubmit={rename} className="flex gap-2 p-0.5">
          <Input
            aria-label="Title"
            autoFocus
            maxLength={200}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
          <Button type="submit" variant="primary" disabled={!title.trim()}>
            Save
          </Button>
        </form>
      </Dialog>
      <Confirm
        open={!!deleting}
        onOpenChange={(open) => !open && setDeleting(null)}
        title="Delete this voiceover?"
        description={`"${deleting?.title}" and its audio file will be deleted. This cannot be undone.`}
        action="Delete"
        onConfirm={() => deleting && remove(deleting)}
      />
    </Page>
  );
}
