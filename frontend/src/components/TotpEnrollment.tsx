import { useEffect, useRef, useState } from "react";
import { accountApi } from "@/api/accounts";
import type { TotpSetupResponse } from "@/api/generated/types.gen";
import { errorText, t } from "@/lib/i18n";

export function TotpEnrollment({
  onEnrolled,
  onSkip,
  onCancel,
  initialSetup,
}: {
  onEnrolled: () => Promise<void>;
  onSkip?: () => Promise<void>;
  onCancel?: () => void;
  initialSetup?: TotpSetupResponse;
}) {
  const [setup, setSetup] = useState<TotpSetupResponse | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const initial = useRef<Promise<TotpSetupResponse> | null>(null);
  useEffect(() => {
    initial.current ??= initialSetup ? Promise.resolve(initialSetup) : accountApi.setupTotp();
    let active = true;
    void initial.current
      .then((result) => {
        if (active) setSetup(result);
      })
      .catch((error: unknown) => {
        if (active) setMessage(errorText(error));
      });
    return () => {
      active = false;
    };
  }, []);
  async function perform(action: () => Promise<void>) {
    setBusy(true);
    setMessage("");
    try {
      await action();
    } catch (error) {
      setMessage(errorText(error));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="totp-enrollment" aria-labelledby="totp-title">
      <h2 id="totp-title">{t("auth.totp")}</h2>
      <p className="auth-description">{t("auth.scanQr")}</p>
      {onSkip && <p className="auth-description">{t("auth.optionalTotp")}</p>}
      {message && <p role="alert">{message}</p>}
      {setup && (
        <>
          <img
            className="auth-qr"
            src={setup.qr_code}
            width={224}
            height={224}
            alt={t("auth.qrAlt")}
          />
          <details className="auth-manual">
            <summary>{t("auth.manualKey")}</summary>
            <p>{t("auth.secret")}</p>
            <code className="auth-secret">{setup.secret}</code>
          </details>
        </>
      )}
      <form
        onSubmit={(event) => {
          event.preventDefault();
          const code = String(new FormData(event.currentTarget).get("code") ?? "");
          void perform(async () => {
            await accountApi.enroll(code);
            await onEnrolled();
          });
        }}
      >
        <label>
          {t("auth.totpCode")}
          <input
            name="code"
            autoComplete="one-time-code"
            inputMode="numeric"
            pattern="[0-9]{6}"
            maxLength={6}
            required
          />
        </label>
        <button type="submit" className="auth-primary" disabled={busy || !setup}>
          {t("auth.confirmTotp")}
        </button>
      </form>
      {onSkip && (
        <button className="auth-secondary" disabled={busy} onClick={() => void perform(onSkip)}>
          {t("auth.skip")}
        </button>
      )}
      {onCancel && (
        <button className="auth-secondary" disabled={busy} onClick={onCancel}>
          {t("auth.cancel")}
        </button>
      )}
    </section>
  );
}
