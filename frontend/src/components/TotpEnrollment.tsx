import { useEffect, useRef, useState } from "react";
import { accountApi } from "@/api/accounts";
import QRCode from "qrcode";

type TotpSetup = Awaited<ReturnType<typeof accountApi.setupTotp>>;
import { errorText, t } from "@/lib/i18n";
import type { SessionResponse } from "@/api/generated/types.gen";
import { useSensitiveAction } from "@/components/useSensitiveAction";

export function TotpEnrollment({
  onEnrolled,
  onCancel,
  initialSetup,
  session,
}: {
  onEnrolled: () => Promise<void>;
  session: SessionResponse;
  onCancel?: () => void;
  initialSetup?: TotpSetup;
}) {
  const [setup, setSetup] = useState<TotpSetup | null>(null);
  const [qr, setQr] = useState("");
  const { run, busy, message, setMessage, confirmation } = useSensitiveAction(session);
  const initial = useRef<Promise<TotpSetup> | null>(null);
  useEffect(() => {
    initial.current ??= initialSetup ? Promise.resolve(initialSetup) : accountApi.setupTotp();
    let active = true;
    void initial.current
      .then(async (result) => {
        const image = await QRCode.toDataURL(result.totp_url);
        if (active) {
          setSetup(result);
          setQr(image);
        }
      })
      .catch((error: unknown) => {
        if (active) setMessage(errorText(error));
      });
    return () => {
      active = false;
    };
  }, []);
  return (
    <section className="totp-enrollment" aria-labelledby="totp-title">
      <h2 id="totp-title">{t("auth.totp")}</h2>
      <p className="auth-description">{t("auth.scanQr")}</p>
      {message && <p role="alert">{message}</p>}
      {setup && (
        <>
          <img className="auth-qr" src={qr} width={224} height={224} alt={t("auth.qrAlt")} />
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
          void run(() => accountApi.enroll(code), onEnrolled);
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
      {confirmation}
      {onCancel && (
        <button className="auth-secondary" disabled={busy} onClick={onCancel}>
          {t("auth.cancel")}
        </button>
      )}
    </section>
  );
}
