import { useQuery } from "@tanstack/react-query";
import { Check, Copy, ExternalLink, Hand, Play, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Button, Confirm, Dialog, IconButton, Input, Page, Section, Segmented, Textarea } from "@/components/ui";
import { type ApiKey, type NewApiKey, api } from "@/lib/api";
import { pause, stopPreview } from "@/lib/player";
import { refresh, useEngine, useSystem } from "@/lib/queries";
import { RealtimeDemo } from "@/lib/realtime";
import { useStore } from "@/lib/store";
import { when } from "@/lib/text";

type Example = "python" | "javascript" | "curl" | "realtime";

function examples(base: string, voice: string, speed: number, needsKey: boolean) {
  const key = needsKey ? "YOUR_API_KEY" : "local";
  return {
    python: `from openai import OpenAI

client = OpenAI(base_url="${base}/v1", api_key="${key}")

with client.audio.speech.with_streaming_response.create(
    model="kokoro",
    voice="${voice}",
    input="Welcome to Voicee.",
    speed=${speed},
) as response:
    response.stream_to_file("welcome.mp3")`,
    javascript: `import { writeFile } from "node:fs/promises";

const response = await fetch("${base}/v1/audio/speech", {
  method: "POST",
  headers: {
    "Content-Type": "application/json",${needsKey ? `\n    Authorization: "Bearer ${key}",` : ""}
  },
  body: JSON.stringify({
    voice: "${voice}",
    input: "Welcome to Voicee.",
    speed: ${speed},
  }),
});
if (!response.ok) throw new Error((await response.json()).error.message);
await writeFile("welcome.mp3", Buffer.from(await response.arrayBuffer()));`,
    curl: `curl ${base}/v1/audio/speech \\
  -H "Content-Type: application/json" \\${needsKey ? `\n  -H "Authorization: Bearer ${key}" \\` : ""}
  -d '{"voice": "${voice}", "input": "Welcome to Voicee.", "speed": ${speed}}' \\
  -o welcome.mp3`,
    realtime: `# pip install websockets
import asyncio, json
from websockets.asyncio.client import connect

async def main():
    async with connect("${base.replace("http", "ws")}/v1/realtime/speech"${needsKey ? `,\n                       additional_headers={"Authorization": "Bearer ${key}"}` : ""}) as ws:
        send = lambda **message: ws.send(json.dumps(message))
        await send(type="start", voice="${voice}", speed=${speed},
                   format="pcm_s16le", sample_rate=24000)
        # Send text as your AI model writes it.
        for word in "Hello, how can I help you today?".split():
            await send(type="text", utterance_id="1", text=word + " ")
        await send(type="flush", utterance_id="1")
        # To interrupt: await send(type="cancel")
        with open("reply.pcm", "wb") as file:
            async for message in ws:
                if isinstance(message, bytes):
                    file.write(message)  # Play or forward this audio.
                elif json.loads(message)["type"] in ("audio_end", "error"):
                    break

asyncio.run(main())`,
  } satisfies Record<Example, string>;
}

function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      toast.error("Copying is blocked here. Select the text and copy it by hand.");
    }
  };
  return (
    <Button className="h-9 px-3" onClick={copy}>
      {copied ? <Check className="text-good size-4" /> : <Copy className="size-4" />}
      {copied ? "Copied" : label}
    </Button>
  );
}

function Realtime() {
  const { options } = useStore();
  const { data: engine } = useEngine();
  const [text, setText] = useState(
    "Thanks for calling, how can I help you today? I can check an order, change a booking, or connect you to someone on our team.",
  );
  const [latency, setLatency] = useState<number | null>(null);
  const [demo, setDemo] = useState<RealtimeDemo | null>(null);
  const live = useRef<RealtimeDemo | null>(null);
  useEffect(() => () => live.current?.interrupt(), []);
  const start = async () => {
    pause();
    stopPreview();
    setLatency(null);
    const session = new RealtimeDemo({
      onFirstAudio: setLatency,
      onEnd: () => {
        live.current = null;
        setDemo(null);
      },
      onError: (message) => toast.error(message),
    });
    live.current = session;
    setDemo(session);
    try {
      await session.start(text, options.voice, options.speed);
    } catch (error) {
      toast.error((error as Error).message);
      session.interrupt();
    }
  };
  return (
    <>
      <Textarea aria-label="Text to speak live" rows={3} value={text} onChange={(e) => setText(e.target.value)} />
      <div className="mt-3 flex flex-wrap items-center gap-3">
        {demo ? (
          <Button onClick={() => demo.interrupt()}>
            <Hand className="size-[18px]" aria-hidden />
            Interrupt
          </Button>
        ) : (
          <Button variant="primary" onClick={start} disabled={!text.trim() || engine?.state !== "ready"}>
            <Play className="size-4 fill-current" aria-hidden />
            Speak live
          </Button>
        )}
        <p role="status" className="text-soft">
          {latency !== null
            ? `First audio arrived after ${latency} ms, counting from the first word sent`
            : demo
              ? "Connecting"
              : ""}
        </p>
      </div>
    </>
  );
}

function Keys({ required }: { required: boolean }) {
  const { data: keys = [] } = useQuery({
    queryKey: ["keys"],
    queryFn: async () => (await api<{ data: ApiKey[] }>("/v1/keys")).data,
  });
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [role, setRole] = useState<"speech" | "admin">("speech");
  const [created, setCreated] = useState<NewApiKey | null>(null);
  const [removing, setRemoving] = useState<ApiKey | null>(null);
  const create = async (event: React.FormEvent) => {
    event.preventDefault();
    try {
      setCreated(await api<NewApiKey>("/v1/keys", "POST", { name: name.trim(), role }));
      setName("");
      await refresh("keys");
    } catch (error) {
      toast.error((error as Error).message);
    }
  };
  const remove = async (key: ApiKey) => {
    try {
      await api(`/v1/keys/${key.id}`, "DELETE");
      await refresh("keys");
    } catch (error) {
      toast.error((error as Error).message);
    }
  };
  return (
    <>
      {!required && (
        <p className="text-soft mb-3">
          You do not need a key now, because only this computer can reach Voicee. Keys become
          required when you host it on a network.
        </p>
      )}
      {keys.length > 0 && (
        <ul className="mb-3">
          {keys.map((key) => (
            <li key={key.id} className="border-line flex items-center gap-3 border-b py-2">
              <div className="min-w-0 flex-1">
                <p className="truncate font-medium">{key.name}</p>
                <p className="text-soft text-sm">
                  {key.prefix}...{"  ·  "}
                  {key.role === "admin" ? "Full access" : "Speech only"}
                  {"  ·  "}
                  {key.last_used ? `Last used ${when(key.last_used)}` : "Never used"}
                </p>
              </div>
              <IconButton label={`Delete ${key.name}`} onClick={() => setRemoving(key)}>
                <Trash2 />
              </IconButton>
            </li>
          ))}
        </ul>
      )}
      <Button onClick={() => setOpen(true)}>Create key</Button>
      <Dialog
        open={open}
        onOpenChange={(value) => {
          setOpen(value);
          if (!value) setCreated(null);
        }}
        title={created ? "Copy your key" : "Create key"}
        description={created ? "This is the only time it is shown. Keep it somewhere safe." : undefined}
      >
        {created ? (
          <div className="flex items-center gap-2 p-0.5">
            <Input readOnly aria-label="New API key" value={created.key} onFocus={(e) => e.target.select()} className="font-mono text-sm" />
            <CopyButton text={created.key} />
          </div>
        ) : (
          <form onSubmit={create} className="space-y-4 p-0.5">
            <div>
              <label htmlFor="key-name" className="mb-1.5 block font-medium">
                Name
              </label>
              <Input id="key-name" placeholder="My voice app" maxLength={60} autoFocus value={name} onChange={(e) => setName(e.target.value)} />
            </div>
            <div>
              <p className="mb-1.5 font-medium">Access</p>
              <Segmented
                label="Access"
                value={role}
                onChange={setRole}
                className="flex"
                options={[
                  { value: "speech", label: "Speech only" },
                  { value: "admin", label: "Full access" },
                ]}
              />
              <p className="text-soft mt-1.5 text-sm">
                {role === "speech"
                  ? "Can generate speech. Best for your apps."
                  : "Can also see history, change settings and manage keys."}
              </p>
            </div>
            <Button type="submit" variant="primary" disabled={!name.trim()} className="w-full">
              Create key
            </Button>
          </form>
        )}
      </Dialog>
      <Confirm
        open={!!removing}
        onOpenChange={(value) => !value && setRemoving(null)}
        title="Delete this key?"
        description={`Apps using "${removing?.name}" will stop working right away.`}
        action="Delete"
        onConfirm={() => removing && remove(removing)}
      />
    </>
  );
}

export function ApiPage() {
  const { options } = useStore();
  const { data: system } = useSystem();
  const [language, setLanguage] = useState<Example>("python");
  const base = location.origin;
  const code = examples(base, options.voice, options.speed, !!system?.keys_required)[language];
  return (
    <Page
      title="API"
      intro="Use Voicee from your own apps. It works with tools made for the OpenAI speech API."
      action={
        <Button onClick={() => window.open("/docs", "_blank", "noopener")}>
          Full reference
          <ExternalLink className="size-4" aria-hidden />
        </Button>
      }
    >
      <Section title="Address" hint="Use this as the base URL.">
        <div className="flex gap-2">
          <Input readOnly aria-label="Base URL" value={`${base}/v1`} onFocus={(e) => e.target.select()} className="font-mono text-sm" />
          <CopyButton text={`${base}/v1`} />
        </div>
      </Section>
      <Section title="Code examples" hint="These use the voice and speed you chose in Studio.">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <Segmented<Example>
            label="Language"
            value={language}
            onChange={setLanguage}
            options={[
              { value: "python", label: "Python" },
              { value: "javascript", label: "JavaScript" },
              { value: "curl", label: "curl" },
              { value: "realtime", label: "Realtime" },
            ]}
          />
          <CopyButton text={code} />
        </div>
        <pre tabIndex={0} aria-label="Code example" className="border-line bg-panel overflow-x-auto rounded-xl border p-4 font-mono text-[13px] leading-relaxed">
          {code}
        </pre>
      </Section>
      <Section title="Realtime test" hint="For voice chat and AI callers. Text goes in word by word, and speech comes back at once.">
        <Realtime />
      </Section>
      <Section title="API keys" hint="Give each app its own key.">
        <Keys required={!!system?.keys_required} />
      </Section>
    </Page>
  );
}
