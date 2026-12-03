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
  | { kind: "validation" | "network" | "http" | "contract" | "timeout" | "cancelled" };

// One budget includes CSRF bootstrap, the operation, and response body reading.
const OPERATION_TIMEOUT_MS = 10_000;

// HTTP status takes precedence for unexpected statuses. Expected 200/422 bodies
// must satisfy their generated contract; malformed 422 is a contract error.
export async function echo(message: string, signal?: AbortSignal): Promise<EchoResult> {
  const controller = new AbortController();
  let timer: ReturnType<typeof setTimeout> | undefined;
  let cancel = () => {};
  const stopped = new Promise<EchoResult>((resolve) => {
    cancel = () => {
      resolve({ kind: "cancelled" });
      controller.abort();
    };
    timer = setTimeout(() => {
      resolve({ kind: "timeout" });
      controller.abort();
    }, OPERATION_TIMEOUT_MS);
  });
  signal?.addEventListener("abort", cancel, { once: true });
  if (signal?.aborted) cancel();
  try {
    // Racing also bounds transports/body readers that fail to honor abort.
    return await Promise.race([stopped, sendEcho(message, controller.signal)]);
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", cancel);
  }
}

async function sendEcho(message: string, signal: AbortSignal): Promise<EchoResult> {
  if (signal.aborted) return { kind: "cancelled" };
  const body = zExampleEchoBody.safeParse({ message });
  if (!body.success) return { kind: "validation" };
  const client = createClient({
    baseUrl: window.location.origin,
    credentials: "same-origin",
    parseAs: "json",
    signal,
  });
  const bootstrap = await csrfBootstrap({ client });
  // An abort-ignoring bootstrap must never trigger the subsequent POST.
  if (signal.aborted) return { kind: "cancelled" };
  if (!bootstrap.response) return { kind: "network" };
  if (bootstrap.response.status !== 200) return { kind: "http" };
  const csrf = zCsrfBootstrapResponse.safeParse(bootstrap.data);
  if (!csrf.success) return { kind: "contract" };

  const result = await exampleEcho({
    client,
    body: body.data,
    headers: { "X-CSRFToken": csrf.data.token },
  });
  if (signal.aborted) return { kind: "cancelled" };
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
