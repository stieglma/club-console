import { useEffect, useRef, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { echo, type EchoResult } from "@/api/echo";
import { t } from "@/lib/i18n";

export function ApiExample() {
  const [message, setMessage] = useState("");
  const [result, setResult] = useState<EchoResult | null>(null);
  const [pending, setPending] = useState(false);
  const activeRequest = useRef<AbortController | null>(null);

  useEffect(
    () => () => {
      activeRequest.current?.abort();
      activeRequest.current = null;
    },
    [],
  );

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (activeRequest.current) return;
    const controller = new AbortController();
    activeRequest.current = controller;
    setResult(null);
    setPending(true);
    try {
      const nextResult = await echo(message, controller.signal);
      if (activeRequest.current === controller) setResult(nextResult);
    } finally {
      if (activeRequest.current === controller) {
        activeRequest.current = null;
        setPending(false);
      }
    }
  }

  return (
    <section className="api-example space-y-4" aria-label={t("example.title")} lang="de">
      <p>{t("example.description")}</p>
      <form className="space-y-3" onSubmit={submit} noValidate aria-busy={pending}>
        <label className="block" htmlFor="message">
          {t("example.message")}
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
        <p id="message-help">{t("example.help")}</p>
        <Button type="submit" disabled={pending}>
          {pending ? t("example.sending") : t("example.send")}
        </Button>
      </form>
      <p role="status" aria-live="polite">
        {pending
          ? t("example.sendingStatus")
          : result?.kind === "success"
            ? `Echo: ${result.data.message} (${t("example.healthy")}: ${t(result.data.healthy ? "example.yes" : "example.no")})`
            : !result
              ? t("example.ready")
              : ""}
      </p>
      {result && result.kind !== "success" && (
        <p role="alert">{t(`example.error.${result.kind}`)}</p>
      )}
    </section>
  );
}
