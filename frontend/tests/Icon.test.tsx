import { render, screen } from "@testing-library/react";
import { expect, test } from "vite-plus/test";
import { Icon } from "@/components/layout/Icon";

test("Lucide icons preserve shell sizing and leave accessible names to controls", () => {
  const { container } = render(
    <button aria-label="Menü öffnen">
      <Icon name="menu" />
    </button>,
  );
  expect(screen.getByRole("button", { name: "Menü öffnen" })).toBeVisible();
  const svg = container.querySelector("svg");
  expect(svg).toHaveClass("lucide");
  expect(svg).toHaveAttribute("width", "20");
  expect(svg).toHaveAttribute("height", "20");
  expect(svg).toHaveAttribute("stroke-width", "1.6");
  expect(svg).toHaveAttribute("aria-hidden", "true");
  expect(svg).toHaveAttribute("focusable", "false");
});
