import { useState } from "react";
import { api, setKey } from "@/lib/api";
import { queryClient } from "@/lib/queries";
import { Button, Input } from "./ui";

export function SignIn({ onDone }: { onDone: () => void }) {
  const [value, setValue] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setKey(value.trim());
    try {
      await api("/v1/system");
      queryClient.clear();
      onDone();
    } catch (problem) {
      setKey("");
      const status = (problem as { status?: number }).status;
      setError(
        status === 403
          ? "This key is for apps only. Use an admin key here."
          : status === 401
            ? "That key is not valid. Check it and try again."
            : (problem as Error).message,
      );
    }
    setBusy(false);
  };
  return (
    <main className="grid h-full place-items-center p-4">
      <form onSubmit={submit} className="w-full max-w-sm">
        <img src="/icon.svg" alt="" className="mb-5 size-11" />
        <h1>Sign in to Voicee</h1>
        <p className="text-soft mt-1 mb-5">
          This server is protected. Enter an admin key. The first one was printed where Voicee was
          started.
        </p>
        <label htmlFor="key" className="mb-1.5 block font-medium">
          Admin key
        </label>
        <Input
          id="key"
          type="password"
          autoComplete="current-password"
          autoFocus
          value={value}
          onChange={(e) => setValue(e.target.value)}
          aria-invalid={!!error}
          aria-describedby="key-error"
        />
        <p id="key-error" role="alert" className="text-bad mt-1.5 min-h-6 text-sm">
          {error}
        </p>
        <Button type="submit" variant="primary" busy={busy} disabled={!value.trim()} className="mt-1 w-full">
          Sign in
        </Button>
      </form>
    </main>
  );
}
