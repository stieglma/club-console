import { render, screen } from "@testing-library/react";
import { expect, test } from "vite-plus/test";
import { App } from "@/App";

test("renders the application shell without product features", () => {
  render(<App />);
  expect(screen.getByRole("heading", { name: "Club Console" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Not configured" })).toBeDisabled();
  expect(screen.getByRole("link", { name: "Third-party notices" })).toHaveAttribute(
    "href",
    `${import.meta.env.BASE_URL}third-party/THIRD_PARTY_NOTICES.txt`,
  );
});
