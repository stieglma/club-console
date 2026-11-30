import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { echo, type EchoResult } from "@/api/echo";

const errors = {
  validation:
    "Enter a message between 1 and 100 characters. The server may also reject invalid input.",
  network: "Could not reach the server. Check your connection and try again.",
  http: "The server could not complete the request. Please try again.",
  contract: "The server returned an unreadable response. Please try again later.",
};

export function App() {
  const [message, setMessage] = useState("");
  const [result, setResult] = useState<EchoResult | null>(null);
  const [pending, setPending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    setResult(null);
    setPending(true);
    try {
      setResult(await echo(message));
    } finally {
      setPending(false);
    }
  }

  return (
    <main className="mx-auto max-w-3xl space-y-4 p-8">
      <h1 className="text-3xl font-semibold">Club Console</h1>
      <p>Try the example API. Authentication and club features are not configured.</p>
      <form className="space-y-3" onSubmit={submit} noValidate aria-busy={pending}>
        <label className="block" htmlFor="message">
          Message
        </label>
        <input
          className="w-full rounded border p-2"
          id="message"
          name="message"
          value={message}
          disabled={pending}
          onChange={(event) => {
            setMessage(event.target.value);
            setResult(null);
          }}
          aria-describedby="message-help"
        />
        <p id="message-help">Use 1–100 characters.</p>
        <Button type="submit" disabled={pending}>
          {pending ? "Sending…" : "Send message"}
        </Button>
      </form>
      <p role="status" aria-live="polite">
        {pending
          ? "Sending your message…"
          : result?.kind === "success"
            ? `Echo: ${result.data.message} (healthy: ${result.data.healthy ? "yes" : "no"})`
            : !result
              ? "Ready to send a message."
              : ""}
      </p>
      {result && result.kind !== "success" && <p role="alert">{errors[result.kind]}</p>}
      <p>
        <a
          className="underline"
          href={`${import.meta.env.BASE_URL}third-party/THIRD_PARTY_NOTICES.txt`}
        >
          Third-party notices
        </a>
      </p>
    </main>
  );
}
