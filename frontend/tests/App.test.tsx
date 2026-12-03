import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vite-plus/test";
import { App } from "@/App";

const success = (message = "Hello", healthy = true) => Response.json({ message, healthy });
function installFetch(...responses: Response[]) {
  const fetch = vi.fn<(request: Request) => Promise<Response>>();
  for (const response of responses) fetch.mockResolvedValueOnce(response);
  vi.stubGlobal("fetch", fetch);
  return fetch;
}
function submit(message = "Hello") {
  fireEvent.change(screen.getByLabelText("Message"), { target: { value: message } });
  fireEvent.click(screen.getByRole("button", { name: "Send message" }));
}
const csrf = () => Response.json({ token: "public-token" });
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

test("renders accessible idle echo form, title and notices", () => {
  render(<App />);
  expect(screen.getByRole("heading", { name: "Club Console" })).toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveTextContent("Ready");
  expect(screen.getByLabelText("Message")).toHaveAccessibleDescription(
    "Use 1–100 Unicode code points. Some visible characters count as several.",
  );
  expect(screen.getByRole("link", { name: "Third-party notices" })).toHaveAttribute(
    "href",
    "/third-party/THIRD_PARTY_NOTICES.txt",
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
  expect(screen.getByRole("button", { name: "Sending…" })).toBeDisabled();
  expect(screen.getByLabelText("Message")).toBeDisabled();
  expect(screen.getByRole("status")).toHaveTextContent("Sending your message");
  fireEvent.click(screen.getByRole("button"));
  expect(fetch).toHaveBeenCalledTimes(2);
  finish(success());
  await screen.findByText("Echo: Hello (healthy: yes)");
  fetch.mockResolvedValueOnce(csrf()).mockResolvedValueOnce(success("Again", false));
  submit("Again");
  expect(screen.queryByText("Echo: Hello (healthy: yes)")).not.toBeInTheDocument();
  await screen.findByText("Echo: Again (healthy: no)");
});

test.each(["", "x".repeat(101)])(
  "local validation announces safe error without a request",
  async (message) => {
    const fetch = installFetch();
    render(<App />);
    submit(message);
    expect(await screen.findByRole("alert")).toHaveTextContent("between 1 and 100");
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
    "between 1 and 100",
  ],
  ["http", new Response("private server", { status: 500 }), "server could not complete"],
  ["invalid JSON", new Response("private invalid JSON"), "unreadable response"],
  ["invalid schema", Response.json({ message: 123, healthy: true }), "unreadable response"],
  ["invalid 422", Response.json({ detail: "private" }, { status: 422 }), "unreadable response"],
] as const)("%s error is safe and retryable", async (_kind, response, expected) => {
  const fetch = installFetch(csrf(), response);
  render(<App />);
  submit();
  expect(await screen.findByRole("alert")).toHaveTextContent(expected);
  expect(screen.queryByText(/private/)).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Send message" })).toBeEnabled();
  fetch.mockResolvedValueOnce(csrf()).mockResolvedValueOnce(success("Retry"));
  submit("Retry");
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  await screen.findByText("Echo: Retry (healthy: yes)");
});

test("network rejection has a distinct safe announcement and clears on editing", async () => {
  installFetch(csrf()).mockRejectedValueOnce(new Error("private network exception"));
  render(<App />);
  submit();
  expect(await screen.findByRole("alert")).toHaveTextContent("Check your connection");
  expect(screen.queryByText(/private/)).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Message"), { target: { value: "Edit" } });
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveTextContent("Ready");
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
  expect(screen.getByRole("alert")).toHaveTextContent("took too long");
  expect(screen.getByLabelText("Message")).toHaveValue("Hello");
  expect(screen.getByLabelText("Message")).toBeEnabled();
  expect(screen.getByRole("button", { name: "Send message" })).toBeEnabled();
  expect(fetch).toHaveBeenCalledTimes(2);
  fetch.mockResolvedValueOnce(csrf()).mockResolvedValueOnce(success("Retry"));
  submit("Retry");
  await act(() => vi.advanceTimersByTimeAsync(0));
  expect(screen.getByRole("status")).toHaveTextContent("Echo: Retry");
  finish(success("Late"));
  await act(() => vi.advanceTimersByTimeAsync(0));
  expect(screen.getByRole("status")).toHaveTextContent("Echo: Retry");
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
  expect(await screen.findByRole("alert")).toHaveTextContent("unreadable response");
  expect(fetch).toHaveBeenCalledTimes(1);
});
