import { useEffect, useRef, useState } from "react";
import { accountApi } from "@/api/accounts";
import type { SessionResponse } from "@/api/generated/types.gen";
import { errorText, t } from "@/lib/i18n";

type Retry = () => Promise<void>;

export function useSensitiveAction(session: SessionResponse) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [confirming, setConfirming] = useState(false);
  const retry = useRef<Retry | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (confirming) dialog.current?.showModal();
  }, [confirming]);
  function cancel() {
    retry.current = null;
    setConfirming(false);
    setMessage("");
  }
  async function run<T>(
    action: () => Promise<T>,
    completed?: (result: T) => Promise<void> | void,
    mayConfirm = true,
  ) {
    setBusy(true);
    setMessage("");
    let result: T;
    try {
      result = await action();
    } catch (error) {
      if (
        mayConfirm &&
        error instanceof Error &&
        "code" in error &&
        error.code === "reauthentication_required"
      ) {
        retry.current = () => run(action, completed, false);
        setConfirming(true);
      } else setMessage(errorText(error));
      setBusy(false);
      return;
    }
    // Never replay a mutation because refreshing its result failed.
    try {
      await completed?.(result);
    } catch (error) {
      setMessage(errorText(error));
    } finally {
      setBusy(false);
    }
  }
  const confirmation = confirming && (
    <dialog
      ref={dialog}
      className="security-card confirmation-dialog"
      aria-labelledby="confirmation-title"
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) cancel();
      }}
    >
      <h2 id="confirmation-title">{t("auth.confirmAction")}</h2>
      <p className="auth-description">{t("auth.confirmDescription")}</p>
      {message && <p role="alert">{message}</p>}
      <form
        onSubmit={(event) => {
          event.preventDefault();
          const data = new FormData(event.currentTarget);
          const password = String(data.get("password") ?? "");
          const code = String(data.get("code") ?? "");
          event.currentTarget.reset();
          setBusy(true);
          setMessage("");
          void (async () => {
            try {
              await accountApi.reauthenticate(password);
              if (session.totp_enrolled) await accountApi.challenge(code, false);
              const action = retry.current;
              retry.current = null;
              setConfirming(false);
              if (action) await action();
            } catch (error) {
              setMessage(errorText(error));
            } finally {
              setBusy(false);
            }
          })();
        }}
      >
        <label>
          {t("auth.currentPassword")}
          <input
            name="password"
            type="password"
            autoComplete="current-password"
            maxLength={1024}
            required
          />
        </label>
        {session.totp_enrolled && (
          <label>
            {t("auth.code")}
            <input name="code" autoComplete="one-time-code" maxLength={32} required />
          </label>
        )}
        <div className="form-actions">
          <button type="submit" className="auth-primary" disabled={busy}>
            {t("auth.confirm")}
          </button>
          <button type="button" disabled={busy} onClick={cancel}>
            {t("auth.cancel")}
          </button>
        </div>
      </form>
    </dialog>
  );
  return { run, busy, message, setMessage, confirmation };
}
