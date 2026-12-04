import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vite-plus/test";
import { ApiExample as App } from "@/components/ApiExample";
import { t } from "@/lib/i18n";

const success = (message = "Hello", healthy = true) => Response.json({ message, healthy });
const status = (message: string, healthy = true) =>
  `Echo: ${message} (${t("example.healthy")}: ${t(healthy ? "example.yes" : "example.no")})`;
function installFetch(...responses: Response[]) {
  const fetch = vi.fn<(request: Request) => Promise<Response>>();
  for (const response of responses) fetch.mockResolvedValueOnce(response);
  vi.stubGlobal("fetch", fetch);
  return fetch;
}
function submit(message = "Hello") {
  fireEvent.change(screen.getByLabelText(t("example.message")), { target: { value: message } });
  fireEvent.click(screen.getByRole("button", { name: t("example.send") }));
}
const csrf = () => Response.json({ token: "public-token" });
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

test("renders an accessible, localized idle echo form", () => {
  render(<App />);
  expect(screen.getByRole("region", { name: t("example.title") })).toHaveAttribute("lang", "de");
  expect(screen.getByRole("status")).toHaveTextContent(t("example.ready"));
  expect(screen.getByLabelText(t("example.message"))).toHaveAccessibleDescription(
    t("example.help"),
  );
});
test("loading disables submission, then success; repeated submissions do not retain stale UI", async () => {
  const fetch = installFetch(csrf());
  let finish: (value: Response) => void = () => {
    throw new Error("Request not started");
  };
  fetch.mockImplementationOnce(
    () =>
      new Promise<Response>((resolve) => {
        finish = resolve;
      }),
  );
  render(<App />);
  submit();
  await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
  expect(screen.getByRole("button", { name: t("example.sending") })).toBeDisabled();
  expect(screen.getByLabelText(t("example.message"))).toBeDisabled();
  expect(screen.getByRole("status")).toHaveTextContent(t("example.sendingStatus"));
  fireEvent.click(screen.getByRole("button"));
  expect(fetch).toHaveBeenCalledTimes(2);
  finish(success());
  await screen.findByText(status("Hello"));
  fetch.mockResolvedValueOnce(csrf()).mockResolvedValueOnce(success("Again", false));
  submit("Again");
  expect(screen.queryByText(status("Hello"))).not.toBeInTheDocument();
  await screen.findByText(status("Again", false));
});
test.each(["", "x".repeat(101)])(
  "local validation announces safe error without a request",
  async (message) => {
    const fetch = installFetch();
    render(<App />);
    submit(message);
    expect(await screen.findByRole("alert")).toHaveTextContent(t("example.error.validation"));
    expect(fetch).not.toHaveBeenCalled();
  },
);
test.each([
  [
    "validation",
    Response.json(
      {
        detail: [
          {
            loc: ["body", "payload", "message"],
            msg: "private validation",
            type: "string_too_long",
            ctx: { private: "private context" },
          },
        ],
      },
      { status: 422 },
    ),
    "example.error.validation",
  ],
  ["http", new Response("private server", { status: 500 }), "example.error.http"],
  ["invalid JSON", new Response("private invalid JSON"), "example.error.contract"],
  ["invalid schema", Response.json({ message: 123, healthy: true }), "example.error.contract"],
  ["invalid 422", Response.json({ detail: "private" }, { status: 422 }), "example.error.contract"],
] as const)("%s error is safe and retryable", async (_kind, response, expected) => {
  const fetch = installFetch(csrf(), response);
  render(<App />);
  submit();
  expect(await screen.findByRole("alert")).toHaveTextContent(t(expected));
  expect(screen.queryByText(/private/)).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: t("example.send") })).toBeEnabled();
  fetch.mockResolvedValueOnce(csrf()).mockResolvedValueOnce(success("Retry"));
  submit("Retry");
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  await screen.findByText(status("Retry"));
});
test("network rejection has a distinct safe announcement and clears on editing", async () => {
  installFetch(csrf()).mockRejectedValueOnce(new Error("private network exception"));
  render(<App />);
  submit();
  expect(await screen.findByRole("alert")).toHaveTextContent(t("example.error.network"));
  expect(screen.queryByText(/private/)).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText(t("example.message")), { target: { value: "Edit" } });
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveTextContent(t("example.ready"));
});
test("timeout restores retained input; a late response cannot overwrite a retry", async () => {
  vi.useFakeTimers();
  let finish!: (response: Response) => void;
  const fetch = installFetch(csrf());
  fetch.mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        finish = resolve;
      }),
  );
  render(<App />);
  submit();
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  expect(screen.getByRole("alert")).toHaveTextContent(t("example.error.timeout"));
  expect(screen.getByLabelText(t("example.message"))).toHaveValue("Hello");
  expect(screen.getByLabelText(t("example.message"))).toBeEnabled();
  expect(screen.getByRole("button", { name: t("example.send") })).toBeEnabled();
  expect(fetch).toHaveBeenCalledTimes(2);
  fetch.mockResolvedValueOnce(csrf()).mockResolvedValueOnce(success("Retry"));
  submit("Retry");
  await act(() => vi.advanceTimersByTimeAsync(0));
  expect(screen.getByRole("status")).toHaveTextContent(status("Retry"));
  finish(success("Late"));
  await act(() => vi.advanceTimersByTimeAsync(0));
  expect(screen.getByRole("status")).toHaveTextContent(status("Retry"));
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(vi.getTimerCount()).toBe(0);
});
test.each(["bootstrap", "post"])("unmount aborts %s and ignores late completion", async (stage) => {
  vi.useFakeTimers();
  let finish!: (response: Response) => void;
  const fetch = installFetch(...(stage === "post" ? [csrf()] : []));
  fetch.mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        finish = resolve;
      }),
  );
  const { unmount } = render(<App />);
  submit();
  await act(() => vi.advanceTimersByTimeAsync(0));
  const request = fetch.mock.calls.at(-1)![0];
  unmount();
  expect(request.signal.aborted).toBe(true);
  await act(() => vi.advanceTimersByTimeAsync(0));
  expect(vi.getTimerCount()).toBe(0);
  finish(stage === "bootstrap" ? csrf() : success("Late"));
  await act(() => vi.advanceTimersByTimeAsync(0));
  expect(fetch).toHaveBeenCalledTimes(stage === "bootstrap" ? 1 : 2);
  expect(screen.queryByRole("status")).not.toBeInTheDocument();
});
test("invalid CSRF bootstrap shows contract error without unsafe request", async () => {
  const fetch = installFetch(Response.json({}));
  render(<App />);
  submit();
  expect(await screen.findByRole("alert")).toHaveTextContent(t("example.error.contract"));
  expect(fetch).toHaveBeenCalledTimes(1);
});
