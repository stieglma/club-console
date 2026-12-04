import { z } from "zod";
import { createClient } from "./generated/client";
import * as sdk from "./generated/sdk.gen";
import * as contract from "./generated/zod.gen";
import type { GroupInput, UpdateAccountInput } from "./generated/types.gen";

class ApiFailure extends Error {
  constructor(
    public readonly kind: "network" | "http" | "contract",
    public readonly code: string = kind,
  ) {
    super(code);
  }
}

type Result = { data?: unknown; error?: unknown; response?: Response };
async function execute<T>(
  schema: z.ZodType<T>,
  operation: (context: Awaited<ReturnType<typeof options>>) => Promise<Result>,
  accepted = [200],
): Promise<T> {
  try {
    const result = await operation(await options());
    if (!result.response) throw new ApiFailure("network");
    const body = result.data ?? result.error;
    if (!accepted.includes(result.response.status)) {
      const code = contract.zApplicationError.safeParse(body);
      const reauthentication = contract.zReauthenticationResponse.safeParse(body);
      const validation = contract.zErrorResponse.safeParse(body);
      const upstreamCode = validation.success ? validation.data.errors?.[0]?.code : undefined;
      if (
        result.response.status === 401 &&
        !reauthentication.success &&
        (!code.success || code.data.code !== "reauthentication_required")
      )
        window.dispatchEvent(new Event("session-invalidated"));
      throw new ApiFailure(
        "http",
        code.success
          ? code.data.code
          : reauthentication.success
            ? "reauthentication_required"
            : (upstreamCode ??
              (result.response.status === 429
                ? "rate_limited"
                : result.response.status === 401
                  ? "authentication_required"
                  : "request_failed")),
      );
    }
    const parsed = schema.safeParse(body);
    if (!parsed.success) throw new ApiFailure("contract");
    return parsed.data;
  } catch (error) {
    if (error instanceof ApiFailure) throw error;
    throw new ApiFailure("network");
  }
}

async function options() {
  const client = createClient({
    baseUrl: window.location.origin,
    credentials: "same-origin",
    signal: AbortSignal.timeout(10_000),
  });
  const bootstrap = await sdk.csrfBootstrap({ client });
  if (!bootstrap.response) throw new ApiFailure("network");
  if (bootstrap.response.status !== 200) throw new ApiFailure("http");
  const csrf = contract.zCsrfResponse.safeParse(bootstrap.data);
  if (!csrf.success) throw new ApiFailure("contract");
  return { client, headers: { "X-CSRFToken": csrf.data.token } };
}

const authentication = contract.zAuthenticatedResponse.or(contract.zAuthenticationResponse);
export const accountApi = {
  session: () =>
    execute(contract.zSessionResponse, (o) => sdk.clubConsoleBackendAccountsApiSession(o)),
  login: (identifier: string, password: string) =>
    execute(
      authentication,
      (o) =>
        sdk.postAllauthBrowserV1AuthLogin({
          ...o,
          body:
            identifier.toLowerCase() === "admin"
              ? { username: "admin", password }
              : { email: identifier, password },
        }),
      [200, 401],
    ),
  challenge: (code: string, pending: boolean) =>
    execute(
      authentication,
      (o) =>
        pending
          ? sdk.postAllauthBrowserV1Auth2FaAuthenticate({ ...o, body: { code } })
          : sdk.postAllauthBrowserV1Auth2FaReauthenticate({ ...o, body: { code } }),
      [200, 401],
    ),
  logout: () =>
    execute(authentication, (o) => sdk.deleteAllauthBrowserV1AuthSession(o), [200, 401]),
  exchange: (token: string) =>
    execute(contract.zSessionResponse, (o) =>
      sdk.clubConsoleBackendAccountsApiExchange({ ...o, body: { token } }),
    ),
  setupPassword: (password: string) =>
    execute(contract.zSessionResponse, (o) =>
      sdk.clubConsoleBackendAccountsApiSetupPassword({ ...o, body: { password } }),
    ),
  finish: () =>
    execute(contract.zSessionResponse, (o) =>
      sdk.clubConsoleBackendAccountsApiFinish({ ...o, body: { recovery_codes_saved: true } }),
    ),
  totp: () =>
    execute(
      contract.zHeadlessTotpSetupInfo,
      (o) => sdk.getAllauthBrowserV1AccountAuthenticatorsTotp(o),
      [404],
    ),
  setupTotp: () =>
    execute(contract.zTotpSetupResponse, (o) => sdk.clubConsoleBackendAccountsApiSetupTotp(o)),
  enroll: (code: string) =>
    execute(contract.zPostAllauthBrowserV1AccountAuthenticatorsTotpResponse, (o) =>
      sdk.postAllauthBrowserV1AccountAuthenticatorsTotp({ ...o, body: { code } }),
    ),
  codes: () =>
    execute(contract.zGetAllauthBrowserV1AccountAuthenticatorsRecoveryCodesResponse, (o) =>
      sdk.getAllauthBrowserV1AccountAuthenticatorsRecoveryCodes(o),
    ),
  regenerateCodes: () =>
    execute(contract.zGetAllauthBrowserV1AccountAuthenticatorsRecoveryCodesResponse, (o) =>
      sdk.postAllauthBrowserV1AccountAuthenticatorsRecoveryCodes(o),
    ),
  reauthenticate: (password: string) =>
    execute(contract.zAuthenticatedResponse, (o) =>
      sdk.postAllauthBrowserV1AuthReauthenticate({ ...o, body: { password } }),
    ),
  changePassword: (current_password: string, new_password: string) =>
    execute(contract.zAuthenticatedResponse, (o) =>
      sdk.postAllauthBrowserV1AccountPasswordChange({
        ...o,
        body: { current_password, new_password },
      }),
    ),
  accounts: (offset = 0) =>
    execute(contract.zAccountPage, (o) =>
      sdk.clubConsoleBackendAccountsApiAccounts({ ...o, query: { offset } }),
    ),
  create: (email: string) =>
    execute(contract.zCreatedAccountResponse, (o) =>
      sdk.clubConsoleBackendAccountsApiCreateAccount({ ...o, body: { email } }),
    ),
  update: (id: number, body: UpdateAccountInput) =>
    execute(contract.zAccountResponse, (o) =>
      sdk.clubConsoleBackendAccountsApiUpdateAccount({ ...o, path: { account_id: id }, body }),
    ),
  deleteAccount: (id: number) =>
    execute(contract.zSuccessResponse, (o) =>
      sdk.clubConsoleBackendAccountsApiDeleteAccount({ ...o, path: { account_id: id } }),
    ),
  memberships: (id: number, groups: number[]) =>
    execute(contract.zAccountResponse, (o) =>
      sdk.clubConsoleBackendAccountsApiMemberships({
        ...o,
        path: { account_id: id },
        body: { groups },
      }),
    ),
  recovery: (id: number) =>
    execute(contract.zLinkResponse, (o) =>
      sdk.clubConsoleBackendAccountsApiPasswordRecovery({ ...o, path: { account_id: id } }),
    ),
  reset: (id: number) =>
    execute(contract.zSuccessResponse, (o) =>
      sdk.clubConsoleBackendAccountsApiAuthenticatorReset({ ...o, path: { account_id: id } }),
    ),
  technical: (id: number, enabled: boolean) =>
    execute(contract.zAccountResponse, (o) =>
      sdk.clubConsoleBackendAccountsApiTechnicalAdmin({
        ...o,
        path: { account_id: id },
        body: { enabled },
      }),
    ),
  groups: () => execute(contract.zGroupList, (o) => sdk.clubConsoleBackendAccountsApiGroups(o)),
  configure: (body: GroupInput) =>
    execute(contract.zGroupResponse, (o) =>
      sdk.clubConsoleBackendAccountsApiConfigureGroup({ ...o, body }),
    ),
  deleteGroup: (id: number) =>
    execute(contract.zSuccessResponse, (o) =>
      sdk.clubConsoleBackendAccountsApiDeleteGroup({ ...o, path: { group_id: id } }),
    ),
  audit: (offset = 0) =>
    execute(contract.zAuditPage, (o) =>
      sdk.clubConsoleBackendAccountsApiAudit({ ...o, query: { offset } }),
    ),
};
