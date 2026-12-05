import { useEffect, useRef, useState, type ReactNode } from "react";
import { accountApi } from "@/api/accounts";
import type { SessionResponse } from "@/api/generated/types.gen";
import { errorText, t } from "@/lib/i18n";
import { ClubBrand } from "@/components/layout/ClubBrand";
import { TotpEnrollment } from "@/components/TotpEnrollment";
import { useSensitiveAction } from "@/components/useSensitiveAction";
import { LockKeyhole } from "lucide-react";
import "./authentication.css";

export function Authentication({
  children,
}: {
  children: (session: SessionResponse, refresh: () => Promise<void>) => ReactNode;
}) {
  const [session, setSession] = useState<SessionResponse | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [recovery, setRecovery] = useState<{ key: string; codes: string[] } | null>(null);
  const recoveryKey = session?.authenticated ? (session.username ?? "") : null;
  const codes =
    recoveryKey !== null && recovery && recovery.key === recoveryKey ? recovery.codes : [];
  const initial = useRef<Promise<SessionResponse> | null>(null);
  const recoveryGeneration = useRef(0);
  async function refresh() {
    setSession(await accountApi.session());
  }
  async function perform(action: () => Promise<unknown>) {
    setBusy(true);
    setMessage("");
    try {
      await action();
      await refresh();
    } catch (error) {
      setMessage(errorText(error));
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    initial.current ??= accountApi.session();
    void initial.current.then(setSession).catch((error: unknown) => setMessage(errorText(error)));
  }, []);
  useEffect(() => {
    recoveryGeneration.current += 1;
    setRecovery(null);
  }, [recoveryKey]);
  useEffect(() => {
    if (!session) return;
    const path = window.location.pathname;
    const state = window.history.state as { returnTo?: string } | null;
    const intended = state?.returnTo;
    const returnTo =
      intended?.startsWith("/") && !intended.startsWith("//")
        ? intended
        : path === "/login"
          ? "/"
          : path;
    const target = session.admitted
      ? codes.length
        ? "/security"
        : returnTo
      : session.authenticated
        ? "/security"
        : "/login";
    if (path !== target) {
      window.history.replaceState(
        session.admitted && !codes.length ? null : { returnTo },
        "",
        target,
      );
      window.dispatchEvent(new PopStateEvent("popstate"));
    }
  }, [session, codes.length]);
  // Recheck policy after tab switches; no credentials or bearer tokens are persisted.
  useEffect(() => {
    const restore = () => {
      if (document.visibilityState === "visible")
        void refresh().catch((error: unknown) => setMessage(errorText(error)));
    };
    document.addEventListener("visibilitychange", restore);
    window.addEventListener("session-invalidated", restore);
    return () => {
      document.removeEventListener("visibilitychange", restore);
      window.removeEventListener("session-invalidated", restore);
    };
  }, []);
  if (session?.admitted && !codes.length) return children(session, refresh);
  const step = session?.step ?? "loading";
  const challenge = step === "challenge" || step === "challenge_login";
  return (
    <main className="authentication">
      <header className="auth-masthead">
        <div className="shell-brand">
          <ClubBrand />
        </div>
      </header>
      <div className="auth-content">
        <section className="security-card auth-card">
          <div className="auth-emblem" aria-hidden="true">
            <LockKeyhole size={24} strokeWidth={1.6} />
          </div>
          <h1>
            {step === "login"
              ? t("auth.title")
              : step === "loading"
                ? t("auth.loading")
                : t("auth.setup")}
          </h1>
          <p className="auth-description">
            {t(
              step === "login"
                ? "auth.loginDescription"
                : step === "password"
                  ? "auth.passwordDescription"
                  : challenge
                    ? "auth.challengeDescription"
                    : "auth.setupDescription",
            )}
          </p>
          {session?.notice && <p role="status">{t(`notice.${session.notice}`)}</p>}
          {message && <p role="alert">{message}</p>}
          {step === "loading" && message && (
            <button onClick={() => void perform(refresh)}>{t("auth.retry")}</button>
          )}
          {step === "enroll_totp" && session && (
            <TotpEnrollment
              session={session}
              onEnrolled={async () => {
                const generation = recoveryGeneration.current;
                const result = await accountApi.codes();
                if (generation !== recoveryGeneration.current) return;
                if (recoveryKey !== null)
                  setRecovery({ key: recoveryKey, codes: result.data.unused_codes });
                await refresh();
              }}
            />
          )}
          {(step === "login" || step === "password" || challenge) && (
            <form
              onSubmit={(event) => {
                event.preventDefault();
                const data = new FormData(event.currentTarget);
                const password = String(data.get("password") ?? "");
                const code = String(data.get("code") ?? "");
                if (
                  step === "password" &&
                  password !== String(data.get("passwordConfirmation") ?? "")
                ) {
                  setMessage(t("error.password_mismatch"));
                  return;
                }
                event.currentTarget.reset();
                void perform(() =>
                  step === "login"
                    ? accountApi.login(String(data.get("identifier")), password)
                    : step === "password"
                      ? accountApi.changePassword(
                          String(data.get("currentPassword") ?? ""),
                          password,
                        )
                      : accountApi.challenge(code, step === "challenge_login"),
                );
              }}
            >
              {step === "login" && (
                <label>
                  {t("auth.identifier")}
                  <input
                    name="identifier"
                    autoComplete="username"
                    pattern="[A-Za-z0-9_.-]+"
                    maxLength={150}
                    autoCapitalize="none"
                    spellCheck={false}
                    required
                  />
                </label>
              )}
              {step === "password" && (
                <label>
                  {t("auth.currentPassword")}
                  <input
                    name="currentPassword"
                    type="password"
                    autoComplete="current-password"
                    required
                    maxLength={1024}
                  />
                </label>
              )}
              {(step === "login" || step === "password") && (
                <label>
                  {t(step === "password" ? "auth.newPassword" : "auth.password")}
                  <input
                    name="password"
                    type="password"
                    autoComplete={step === "password" ? "new-password" : "current-password"}
                    required
                    minLength={step === "password" ? 12 : 1}
                    maxLength={1024}
                  />
                </label>
              )}
              {step === "password" && (
                <label>
                  {t("auth.repeatPassword")}
                  <input
                    name="passwordConfirmation"
                    type="password"
                    autoComplete="new-password"
                    required
                    maxLength={1024}
                  />
                </label>
              )}
              {challenge && (
                <label>
                  {t("auth.code")}
                  <input name="code" autoComplete="one-time-code" required maxLength={32} />
                </label>
              )}
              <button type="submit" className="auth-primary" disabled={busy}>
                {t("auth.continue")}
              </button>
            </form>
          )}
          {codes.length > 0 && (
            <>
              <h2>{t("auth.codes")}</h2>
              <p>{t("auth.saveCodes")}</p>
              <ul>
                {codes.map((code) => (
                  <li key={code}>
                    <code>{code}</code>
                  </li>
                ))}
              </ul>
              <button className="auth-primary" disabled={busy} onClick={() => setRecovery(null)}>
                {t("auth.saved")}
              </button>
            </>
          )}
          {(session?.authenticated || challenge) && (
            <button
              className="auth-secondary"
              disabled={busy}
              onClick={() => void perform(accountApi.logout)}
            >
              {t("auth.logout")}
            </button>
          )}
        </section>
      </div>
    </main>
  );
}

export function PersonalSecurity({
  session,
  refresh,
}: {
  session: SessionResponse;
  refresh: () => Promise<void>;
}) {
  const [enrolling, setEnrolling] = useState(false);
  const [enrollmentSetup, setEnrollmentSetup] =
    useState<Awaited<ReturnType<typeof accountApi.setupTotp>>>();
  const [codes, setCodes] = useState<string[]>([]);
  const { run, busy, message, setMessage, confirmation } = useSensitiveAction(session);
  useEffect(() => {
    if (!session.totp_enrolled) setCodes([]);
  }, [session.username, session.totp_enrolled]);
  return (
    <section className="security-card personal-security">
      {message && <p role="status">{message}</p>}
      <section className="security-section">
        <h2>{t("auth.changePassword")}</h2>
        <form
          className="credential-form"
          onSubmit={(event) => {
            event.preventDefault();
            const form = event.currentTarget;
            const data = new FormData(form);
            const current = String(data.get("password") ?? "");
            const next = String(data.get("newPassword") ?? "");
            const confirmation = String(data.get("passwordConfirmation") ?? "");
            const code = String(data.get("code") ?? "");
            if (next !== confirmation) {
              setMessage(t("error.password_mismatch"));
              return;
            }
            void run(
              async () => {
                await accountApi.reauthenticate(current);
                if (session.totp_enrolled) await accountApi.challenge(code, false);
                return accountApi.changePassword(current, next);
              },
              async () => {
                form.reset();
                await refresh();
                setMessage(t("auth.passwordChanged"));
              },
            );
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
          <label>
            {t("auth.newPassword")}
            <input
              name="newPassword"
              type="password"
              autoComplete="new-password"
              minLength={12}
              maxLength={1024}
              required
            />
          </label>
          <label>
            {t("auth.repeatPassword")}
            <input
              name="passwordConfirmation"
              type="password"
              autoComplete="new-password"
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
              {t("auth.changePassword")}
            </button>
          </div>
        </form>
      </section>
      <section className="security-section">
        {(!enrolling || session.totp_enrolled) && <h2>{t("auth.totp")}</h2>}
        {!session.totp_enrolled ? (
          enrolling ? (
            <TotpEnrollment
              session={session}
              initialSetup={enrollmentSetup}
              onEnrolled={async () => {
                const result = await accountApi.codes();
                setCodes(result.data.unused_codes);
                setEnrolling(false);
                setEnrollmentSetup(undefined);
                await refresh();
              }}
              onCancel={() => {
                setEnrolling(false);
                setEnrollmentSetup(undefined);
              }}
            />
          ) : (
            <>
              <p className="auth-description">{t("auth.optionalTotp")}</p>
              <button
                disabled={busy}
                onClick={() =>
                  void run(
                    () => accountApi.setupTotp(),
                    (result) => {
                      setCodes([]);
                      setEnrollmentSetup(result);
                      setEnrolling(true);
                    },
                  )
                }
              >
                {t("auth.enableTotp")}
              </button>
            </>
          )
        ) : (
          <>
            <p className="auth-description">{t("auth.totpEnabled")}</p>
            <button
              disabled={busy}
              onClick={() =>
                void run(
                  () => accountApi.regenerateCodes(),
                  (result) => {
                    setCodes(result.data.unused_codes);
                  },
                )
              }
            >
              {t("auth.regenerate")}
            </button>
          </>
        )}
        {codes.length > 0 && (
          <>
            <p>{t("auth.saveCodes")}</p>
            <ul>
              {codes.map((code) => (
                <li key={code}>
                  <code>{code}</code>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
      {confirmation}
    </section>
  );
}
