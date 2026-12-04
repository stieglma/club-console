import { expect, test } from "vite-plus/test";
import {
  auditActionLabel,
  auditDescription,
  auditTarget,
  catalogueLabel,
  dateTime,
  errorText,
  formatNumber,
  t,
} from "@/lib/i18n";

test("catalogue labels and audit actions preserve unknown identifiers safely", () => {
  expect(catalogueLabel("role", "user_reader")).toBe(t("role.user_reader"));
  expect(catalogueLabel("permission", "users.read")).toBe(t("permission.users.read"));
  expect(catalogueLabel("role", "future_role")).toBe("future_role");
  expect(auditActionLabel("account.created")).toBe(t("audit.account.created"));
  expect(auditActionLabel("future.event")).toBe(t("audit.change"));
  expect(formatNumber(1234)).toBe("1.234");
  expect(dateTime("2026-01-02T12:30:00Z")).toContain("02.01.2026");
});

test("errors show localized stable codes rather than raw diagnostics", () => {
  for (const code of ["session_expired", "authentication_required", "invalid_setup_link"])
    expect(errorText(new Error(code))).toBe(t("auth.expired"));
  expect(errorText(Object.assign(new Error("private detail"), { code: "forbidden" }))).toBe(
    t("error.forbidden"),
  );
  for (const error of [new Error("private detail"), null, "private detail", {}])
    expect(errorText(error)).toBe(t("error.request_failed"));
});

test("audit targets prefer retained labels then group names and handle malformed records", () => {
  expect(auditTarget({ target_label: "Retained", details: {} })).toBe("Retained");
  expect(auditTarget({ details: { after: { name: "New" }, before: { name: "Old" } } })).toBe("New");
  expect(auditTarget({ details: { before: { name: "Old" } } })).toBe("Old");
  for (const value of [null, [], "invalid", 7, { name: 7 }, {}])
    expect(auditTarget({ details: { after: value } })).toBe("—");
});

const describe = (action: string, details: Record<string, unknown>) =>
  auditDescription({ action, details });

test("membership audit descriptions retain string names only", () => {
  expect(
    describe("account.memberships_changed", { before_names: ["Old", 1], after_names: ["New"] }),
  ).toBe(`${t("audit.before")}: Old → ${t("audit.after")}: New`);
  expect(describe("account.memberships_changed", { before_names: null, after_names: [] })).toBe(
    `${t("audit.before")}: — → ${t("audit.after")}: —`,
  );
});

test("account audits explain privilege, email and state changes", () => {
  expect(describe("account.technical_admin_changed", { after: true })).toBe(t("audit.enabled"));
  expect(describe("account.technical_admin_changed", { after: false })).toBe(t("audit.revoked"));
  expect(describe("account.updated", { email_changed: true })).toBe(t("audit.emailChanged"));
  for (const state of ["disabled", "pending", "active"] as const)
    expect(describe("account.updated", { before: { state: "other" }, after: { state } })).toBe(
      t(`state.${state}`),
    );
  expect(
    describe("account.updated", { before: { state: "active" }, after: { state: "active" } }),
  ).toBe("");
  expect(describe("account.updated", { after: { state: 1 } })).toBe("");
  expect(describe("future.action", {})).toBe("");
});

test("group audits describe rename, roles, membership policy and delegation", () => {
  expect(
    describe("group.configured", {
      before: { name: "Old" },
      after: {
        name: "New",
        roles: ["user_reader", 7],
        membership_management: "technical",
        broad_delegation: true,
      },
    }),
  ).toBe(
    `Old → New · ${t("admin.roles")}: ${t("role.user_reader")} · ${t("admin.technicalOnly")} · ${t("admin.broad")}`,
  );
  expect(
    describe("group.configured", { after: { roles: [], membership_management: "user_admin" } }),
  ).toBe(`${t("admin.roles")}: — · ${t("admin.userAdmins")}`);
  expect(describe("group.configured", { before: { name: "Old" }, after: {} })).toBe("Old → ");
  expect(describe("group.configured", { before: { name: "Same" }, after: { name: "Same" } })).toBe(
    "",
  );
  expect(describe("group.configured", {})).toBe("");
});
