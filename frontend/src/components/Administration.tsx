import { Fragment, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { ReactNode } from "react";
import { accountApi } from "@/api/accounts";
import type {
  AccountPage,
  AccountResponse,
  AuditPage,
  GroupInput,
  GroupList,
  SessionResponse,
} from "@/api/generated/types.gen";
import {
  catalogueLabel,
  dateTime,
  errorText,
  formatNumber,
  t,
  auditActionLabel,
  auditDescription,
  auditTarget,
} from "@/lib/i18n";
import { useSensitiveAction } from "@/components/useSensitiveAction";

export function Administration({
  section,
  session,
  refresh,
}: {
  section: "accounts" | "groups" | "audit";
  session: SessionResponse;
  refresh: () => Promise<void>;
}) {
  const [accounts, setAccounts] = useState<AccountPage>({ count: 0, items: [] });
  const [groups, setGroups] = useState<GroupList>({ groups: [], roles: [] });
  const [audit, setAudit] = useState<AuditPage>({ count: 0, items: [] });
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  const [links, setLinks] = useState<Record<number, string>>({});
  useEffect(() => {
    if (selected === null) setLinks({});
  }, [selected]);
  const { run, busy, message, setMessage, confirmation } = useSensitiveAction(session);
  const write = (session.permissions ?? []).includes("users.write");
  const allowed =
    section === "accounts"
      ? (session.permissions ?? []).includes("users.read")
      : section === "groups"
        ? session.technical_admin || (session.permissions ?? []).includes("access.read")
        : session.technical_admin;
  async function load() {
    if (!allowed) return;
    if (section === "audit") setAudit(await accountApi.audit(offset));
    else {
      setGroups(await accountApi.groups());
      if (section === "accounts") setAccounts(await accountApi.accounts(offset));
    }
  }
  useEffect(() => {
    setMessage("");
    void load().catch((error: unknown) => setMessage(errorText(error)));
  }, [section, offset, allowed]);
  async function updated() {
    await refresh();
    await load();
  }
  async function perform(action: () => Promise<unknown>) {
    await run(action, updated);
  }
  if (!allowed) return <p role="alert">{t("error.forbidden")}</p>;
  const count = section === "audit" ? audit.count : accounts.count;
  return (
    <section className="security-card administration">
      {message && <p role="status">{message}</p>}
      {section === "accounts" && (
        <>
          {write && creating && (
            <AccountDialog busy={busy} onClose={() => setCreating(false)}>
              {message && <p role="status">{message}</p>}
              <form
                className="account-create"
                onSubmit={(event) => {
                  event.preventDefault();
                  const form = event.currentTarget;
                  const username = String(new FormData(form).get("username") ?? "");
                  void run(
                    () => accountApi.create(username),
                    async (created) => {
                      form.reset();
                      setCreating(false);
                      setLinks({ [created.id]: created.temporary_password });
                      setSelected(created.id);
                      setAccounts((previous) => ({
                        count: previous.count + 1,
                        items: [
                          created,
                          ...previous.items.filter((item) => item.id !== created.id),
                        ].slice(0, 25),
                      }));
                      await refresh();
                      if (offset) setOffset(0);
                      else await load();
                    },
                  );
                }}
              >
                <label>
                  {t("admin.username")}
                  <input
                    name="username"
                    autoComplete="off"
                    pattern="[A-Za-z0-9_.-]+"
                    required
                    maxLength={150}
                  />
                </label>
                <p className="auth-description">{t("admin.createHelp")}</p>
                <footer className="account-dialog-footer">
                  <button type="button" disabled={busy} onClick={() => setCreating(false)}>
                    {t("auth.cancel")}
                  </button>
                  <button type="submit" className="auth-primary" disabled={busy}>
                    {t("admin.create")}
                  </button>
                </footer>
              </form>
            </AccountDialog>
          )}
          <div className="table-scroll">
            <table className="management-table">
              <thead>
                <tr>
                  <th scope="col">{t("admin.account")}</th>
                  <th scope="col">{t("admin.status")}</th>
                  <th scope="col">{t("admin.groups")}</th>
                  <th scope="col" className="account-table-actions">
                    <span className="sr-only">{t("admin.actions")}</span>
                    {write && (
                      <button
                        className="auth-primary account-create-trigger"
                        disabled={busy}
                        aria-haspopup="dialog"
                        onClick={() => {
                          setMessage("");
                          setCreating(true);
                        }}
                      >
                        {t("admin.create")}
                      </button>
                    )}
                  </th>
                </tr>
              </thead>
              <tbody>
                {accounts.items.map((account) => (
                  <Fragment key={account.id}>
                    <tr>
                      <td>
                        <strong>{account.username}</strong>
                      </td>
                      <td>
                        <span className={`state-badge state-${account.state}`}>
                          {t(
                            account.state === "disabled"
                              ? "state.disabled"
                              : account.state === "pending"
                                ? "state.pending"
                                : "state.active",
                          )}
                        </span>
                        {account.technical_admin && (
                          <small className="account-capability">{t("admin.technical")}</small>
                        )}
                      </td>
                      <td>
                        {groups.groups
                          .filter((group) => account.groups.includes(group.id))
                          .map((group) => group.name)
                          .join(", ") || <span className="muted">{t("admin.noGroups")}</span>}
                      </td>
                      <td>
                        {write && (session.technical_admin || !account.technical_admin) && (
                          <button
                            disabled={busy}
                            aria-haspopup="dialog"
                            onClick={() => setSelected(account.id)}
                          >
                            {t("admin.edit")}
                          </button>
                        )}
                      </td>
                    </tr>
                    {selected === account.id && (
                      <AccountDialog
                        account={account}
                        busy={busy}
                        onClose={() => {
                          setSelected(null);
                          setLinks({});
                        }}
                      >
                        {message && <p role="status">{message}</p>}
                        {links[account.id] && (
                          <div className="account-setup-link">
                            <label>
                              {t("admin.temporaryPassword")}
                              <input
                                readOnly
                                value={links[account.id]}
                                spellCheck={false}
                                onFocus={(event) => event.currentTarget.select()}
                              />
                            </label>
                            <button
                              onClick={() => {
                                const link = links[account.id];
                                if (!link) return;
                                if (!navigator.clipboard) {
                                  setMessage(t("admin.copyManually"));
                                  return;
                                }
                                void navigator.clipboard
                                  .writeText(link)
                                  .then(() => setMessage(t("admin.linkCopied")))
                                  .catch(() => setMessage(t("admin.copyManually")));
                              }}
                            >
                              {t("admin.copy")}
                            </button>
                            <p className="auth-description">{t("admin.linkHelp")}</p>
                          </div>
                        )}
                        <AccountEditor
                          account={account}
                          groups={groups}
                          session={session}
                          busy={busy}
                          perform={perform}
                          onClose={() => setSelected(null)}
                          issueLink={() =>
                            void run(
                              () => accountApi.recovery(account.id),
                              async (result) => {
                                setLinks((previous) => ({
                                  ...previous,
                                  [account.id]: result.temporary_password,
                                }));
                                await updated();
                              },
                            )
                          }
                        />
                      </AccountDialog>
                    )}
                  </Fragment>
                ))}
                {!accounts.items.length && (
                  <tr>
                    <td colSpan={4} className="muted">
                      {t("admin.noAccounts")}
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </>
      )}
      {section === "groups" && (
        <div className="group-editors">
          {[
            ...groups.groups,
            ...(session.technical_admin
              ? [
                  {
                    id: null,
                    name: "",
                    roles: [] as string[],
                    membership_management: "technical",
                    broad_delegation: false,
                  },
                ]
              : []),
          ].map((group) => (
            <article className="group-editor" key={group.id ?? "new"}>
              <h2>{group.name || t("admin.newGroup")}</h2>
              <form
                onSubmit={(event) => {
                  event.preventDefault();
                  if (!session.technical_admin) return;
                  const data = new FormData(event.currentTarget);
                  const input: GroupInput = {
                    id: group.id,
                    name: String(data.get("name")),
                    roles: data.getAll("roles").map(String),
                    membership_management: String(data.get("policy")),
                    broad_delegation: data.has("broad"),
                  };
                  void perform(() => accountApi.configure(input));
                }}
              >
                <fieldset disabled={!session.technical_admin}>
                  <label>
                    {t("admin.name")}
                    <input name="name" defaultValue={group.name} required maxLength={150} />
                  </label>
                  <label>
                    {t("admin.policy")}
                    <select name="policy" defaultValue={group.membership_management}>
                      <option value="technical">{t("admin.technicalOnly")}</option>
                      <option value="user_admin">{t("admin.userAdmins")}</option>
                    </select>
                  </label>
                  <label>
                    <input name="broad" type="checkbox" defaultChecked={group.broad_delegation} />
                    {t("admin.broad")}
                  </label>
                  <fieldset>
                    <legend>{t("admin.roles")}</legend>
                    {groups.roles.map((role) => (
                      <label key={role.id}>
                        <input
                          name="roles"
                          value={role.id}
                          type="checkbox"
                          defaultChecked={group.roles.includes(role.id)}
                        />
                        <span>
                          {catalogueLabel("role", role.id)}
                          <small>
                            {role.permissions
                              .map((permission) => catalogueLabel("permission", permission))
                              .join(", ")}
                          </small>
                        </span>
                      </label>
                    ))}
                  </fieldset>
                  {session.technical_admin && (
                    <div className="form-actions">
                      <button type="submit" className="auth-primary" disabled={busy}>
                        {t("admin.save")}
                      </button>
                    </div>
                  )}
                </fieldset>
              </form>
              {session.technical_admin && group.id !== null && (
                <button
                  disabled={busy}
                  onClick={() => {
                    if (window.confirm(t("admin.confirmDelete")))
                      void perform(() => accountApi.deleteGroup(group.id as number));
                  }}
                >
                  {t("admin.delete")}
                </button>
              )}
            </article>
          ))}
        </div>
      )}
      {section === "audit" && (
        <>
          <p className="auth-description">{t("audit.description")}</p>
          <div className="table-scroll">
            <table className="management-table audit-table">
              <thead>
                <tr>
                  <th scope="col">{t("audit.when")}</th>
                  <th scope="col">{t("audit.action")}</th>
                  <th scope="col">{t("audit.target")}</th>
                  <th scope="col">{t("audit.actor")}</th>
                </tr>
              </thead>
              <tbody>
                {audit.items.map((event) => (
                  <tr key={event.id}>
                    <td>
                      <time dateTime={event.occurred_at}>{dateTime(event.occurred_at)}</time>
                    </td>
                    <td>
                      <strong>{auditActionLabel(event.action)}</strong>
                      <p className="audit-description">{auditDescription(event)}</p>
                    </td>
                    <td>{auditTarget(event)}</td>
                    <td>
                      {event.actor_label || event.actor_identity || t("audit.system")}
                      {event.actor_label && event.actor_identity && (
                        <small>{event.actor_identity}</small>
                      )}
                    </td>
                  </tr>
                ))}
                {!audit.items.length && (
                  <tr>
                    <td colSpan={4}>{t("audit.empty")}</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </>
      )}
      {section !== "groups" && (
        <nav className="pagination" aria-label={t("admin.pagination")}>
          <button
            disabled={offset === 0 || busy}
            onClick={() => {
              setSelected(null);
              setOffset(Math.max(0, offset - 25));
            }}
          >
            {t("admin.previous")}
          </button>
          <span>
            {formatNumber(Math.min(offset + 1, count))}–{formatNumber(Math.min(offset + 25, count))}{" "}
            / {formatNumber(count)}
          </span>
          <button
            disabled={offset + 25 >= count || busy}
            onClick={() => {
              setSelected(null);
              setOffset(offset + 25);
            }}
          >
            {t("admin.next")}
          </button>
        </nav>
      )}
      {confirmation}
    </section>
  );
}

function AccountDialog({
  account,
  busy,
  onClose,
  children,
}: {
  account?: AccountResponse;
  busy: boolean;
  onClose: () => void;
  children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => element?.close();
  }, []);
  return createPortal(
    <dialog
      ref={dialog}
      className="security-card account-dialog"
      aria-labelledby={`account-title-${account?.id ?? "new"}`}
      aria-describedby={account ? `account-subtitle-${account.id}` : undefined}
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) onClose();
      }}
    >
      <header className="account-dialog-header">
        <div>
          <h2 id={`account-title-${account?.id ?? "new"}`}>
            {t(account ? "admin.editAccount" : "admin.create")}
          </h2>
          {account && (
            <p id={`account-subtitle-${account.id}`} className="account-dialog-identity">
              <span>{account.username}</span>
              <code title={t("admin.identity")}>{account.identity}</code>
            </p>
          )}
        </div>
        <button type="button" disabled={busy} aria-label={t("admin.close")} onClick={onClose}>
          ×
        </button>
      </header>
      {children}
    </dialog>,
    document.body,
  );
}

function AccountEditor({
  account,
  groups,
  session,
  busy,
  perform,
  onClose,
  issueLink,
}: {
  account: AccountResponse;
  groups: GroupList;
  session: SessionResponse;
  busy: boolean;
  perform: (action: () => Promise<unknown>) => Promise<void>;
  onClose: () => void;
  issueLink: () => void;
}) {
  return (
    <>
      <form
        id={`account-form-${account.id}`}
        className="account-editor-form"
        onSubmit={(event) => {
          event.preventDefault();
          const data = new FormData(event.currentTarget);
          const username = String(data.get("username") ?? account.username);
          const ids = data.getAll("groups").map(Number);
          void perform(async () => {
            if (!account.bootstrap && username !== account.username)
              await accountApi.update(account.id, { username });
            if (
              ids.length !== account.groups.length ||
              ids.some((id) => !account.groups.includes(id))
            )
              await accountApi.memberships(account.id, ids);
          });
        }}
      >
        {!account.bootstrap && (
          <label>
            {t("admin.username")}
            <input
              key={account.username}
              name="username"
              autoComplete="off"
              pattern="[A-Za-z0-9_.-]+"
              defaultValue={account.username}
              required
              maxLength={150}
            />
          </label>
        )}
        <fieldset className="membership-options" key={account.groups.join(",")}>
          <legend>{t("admin.groups")}</legend>
          {groups.groups.map((group) => (
            <label key={group.id}>
              <input
                type="checkbox"
                name="groups"
                value={group.id}
                defaultChecked={account.groups.includes(group.id)}
              />
              {group.name}
            </label>
          ))}
        </fieldset>
      </form>
      <div className="account-actions">
        <h3>{t("admin.security")}</h3>
        <button disabled={busy} onClick={issueLink}>
          {t("admin.recovery")}
        </button>
        <button
          disabled={busy}
          onClick={() => {
            if (window.confirm(t("admin.confirmReset")))
              void perform(() => accountApi.reset(account.id));
          }}
        >
          {t("admin.reset")}
        </button>
        {!account.bootstrap && (
          <button
            disabled={busy}
            onClick={() => {
              if (window.confirm(t("admin.confirmState")))
                void perform(() =>
                  accountApi.update(account.id, { active: account.state === "disabled" }),
                );
            }}
          >
            {t(account.state === "disabled" ? "admin.activate" : "admin.deactivate")}
          </button>
        )}
        {!account.bootstrap && (
          <button
            className="account-delete"
            disabled={busy}
            onClick={() => {
              if (window.confirm(t("admin.confirmDeleteAccount")))
                void perform(() => accountApi.deleteAccount(account.id));
            }}
          >
            {t("admin.deleteAccount")}
          </button>
        )}
        {session.technical_admin && !account.bootstrap && (
          <label>
            <input
              disabled={busy}
              type="checkbox"
              checked={account.technical_admin}
              onChange={(event) => {
                const enabled = event.target.checked;
                if (window.confirm(t("admin.confirmState")))
                  void perform(() => accountApi.technical(account.id, enabled));
              }}
            />
            {t("admin.technical")}
          </label>
        )}
      </div>
      <p className="auth-description account-notice">{t("auth.manualNotice")}</p>
      <footer className="account-dialog-footer">
        <button type="button" disabled={busy} onClick={onClose}>
          {t("auth.cancel")}
        </button>
        <button
          className="auth-primary"
          type="submit"
          form={`account-form-${account.id}`}
          disabled={busy}
        >
          {t("admin.save")}
        </button>
      </footer>
    </>
  );
}
