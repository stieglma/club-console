import de from "./de.json";

export type TranslationKey = keyof typeof de;
export const t = (key: TranslationKey) => de[key];
export const catalogueLabel = (kind: "role" | "permission", id: string) => {
  const key = `${kind}.${id}`;
  return key in de ? de[key as TranslationKey] : id;
};
export const formatNumber = (value: number) => new Intl.NumberFormat("de-DE").format(value);
export const dateTime = (value: string) =>
  new Intl.DateTimeFormat("de-DE", { dateStyle: "medium", timeStyle: "short" }).format(
    new Date(value),
  );
export function errorText(error: unknown) {
  const code =
    error instanceof Error && "code" in error
      ? String(error.code)
      : error instanceof Error
        ? error.message
        : "request_failed";
  if (["session_expired", "authentication_required"].includes(code)) return t("auth.expired");
  const key = `error.${code}`;
  return key in de ? de[key as TranslationKey] : t("error.request_failed");
}

export function auditActionLabel(action: string): string {
  const key = `audit.${action}`;
  return key in de ? de[key as TranslationKey] : t("audit.change");
}
function record(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}
function names(value: unknown): string {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string").join(", ")
    : "";
}
export function auditTarget(event: {
  target_label?: string | null;
  target_identity?: string | null;
  details: Record<string, unknown>;
}): string {
  if (event.target_identity)
    return event.target_label
      ? `${event.target_label} (${event.target_identity})`
      : event.target_identity;
  if (event.target_label) return event.target_label;
  const value = record(event.details.after).name ?? record(event.details.before).name;
  return typeof value === "string" ? value : "—";
}
export function auditDescription(event: {
  action: string;
  details: Record<string, unknown>;
}): string {
  const data = event.details;
  const before = record(data.before);
  const after = record(data.after);
  if (event.action === "account.memberships_changed") {
    return `${t("audit.before")}: ${names(data.before_names) || "—"} → ${t("audit.after")}: ${names(data.after_names) || "—"}`;
  }
  if (event.action === "account.technical_admin_changed")
    return t(data.after === true ? "audit.enabled" : "audit.revoked");
  if (event.action === "account.updated") {
    const changes: string[] = [];
    if (data.username_changed) changes.push(t("audit.usernameChanged"));
    if (data.email_changed) changes.push(t("audit.emailChanged"));
    if (before.state !== after.state && typeof after.state === "string")
      changes.push(
        t(
          after.state === "disabled"
            ? "state.disabled"
            : after.state === "pending"
              ? "state.pending"
              : "state.active",
        ),
      );
    return changes.join(" · ");
  }
  if (event.action === "group.configured") {
    const descriptions: string[] = [];
    if (typeof before.name === "string" && before.name !== after.name)
      descriptions.push(`${before.name} → ${String(after.name ?? "")}`);
    if (Array.isArray(after.roles))
      descriptions.push(
        `${t("admin.roles")}: ${
          after.roles
            .filter((role): role is string => typeof role === "string")
            .map((role) => catalogueLabel("role", role))
            .join(", ") || "—"
        }`,
      );
    if (typeof after.membership_management === "string")
      descriptions.push(
        t(after.membership_management === "technical" ? "admin.technicalOnly" : "admin.userAdmins"),
      );
    if (after.broad_delegation === true) descriptions.push(t("admin.broad"));
    return descriptions.join(" · ");
  }
  return "";
}
