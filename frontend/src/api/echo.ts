import { createClient } from "./generated/client";
import { csrfBootstrap, exampleEcho } from "./generated/sdk.gen";
import type { ExampleResponse } from "./generated/types.gen";
import {
  zCsrfBootstrapResponse,
  zExampleEchoBody,
  zExampleEchoResponse,
  zValidationResponse,
} from "./generated/zod.gen";

export type EchoResult =
  | { kind: "success"; data: ExampleResponse }
  | { kind: "validation" | "network" | "http" | "contract" };

// HTTP status takes precedence for unexpected statuses. Expected 200/422 bodies
// must satisfy their generated contract; malformed 422 is a contract error.
export async function echo(message: string): Promise<EchoResult> {
  const body = zExampleEchoBody.safeParse({ message });
  if (!body.success) return { kind: "validation" };
  const client = createClient({
    baseUrl: window.location.origin,
    credentials: "same-origin",
    parseAs: "json",
  });
  const bootstrap = await csrfBootstrap({ client });
  if (!bootstrap.response) return { kind: "network" };
  if (bootstrap.response.status !== 200) return { kind: "http" };
  const csrf = zCsrfBootstrapResponse.safeParse(bootstrap.data);
  if (!csrf.success) return { kind: "contract" };

  const result = await exampleEcho({
    client,
    body: body.data,
    headers: { "X-CSRFToken": csrf.data.token },
  });
  if (!result.response) return { kind: "network" };
  if (result.response.status === 422) {
    return {
      kind: zValidationResponse.safeParse(result.error).success ? "validation" : "contract",
    };
  }
  if (result.response.status !== 200) return { kind: "http" };
  const response = zExampleEchoResponse.safeParse(result.data);
  return response.success ? { kind: "success", data: response.data } : { kind: "contract" };
}
