import { afterEach, expect, test } from "bun:test";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { ResourceLink } from "./ResourceLink";

afterEach(cleanup);

for (const path of ["folder//note.md", "/leading.md", "folder/literal%2Fname.md"]) {
  test(`React Router's generated link keeps separators literal: ${path}`, () => {
    render(<MemoryRouter>
      <ResourceLink space="team" path={path}>Local note</ResourceLink>
    </MemoryRouter>);
    const link = screen.getByRole("link", { name: "Local note" }) as HTMLAnchorElement;
    expect(decodeURIComponent(new URL(link.href).pathname)).toBe(`/s/team/engram/${path}`);
  });
}

test("unsafe stored names remain visible without a request URL", () => {
  render(<MemoryRouter>
    <ResourceLink space="team" path="a/../note.md">Legacy note</ResourceLink>
  </MemoryRouter>);
  const link = screen.getByText("Legacy note");
  expect(link.getAttribute("href")).toBeNull();
  expect(link.getAttribute("aria-disabled")).toBe("true");
  expect(link.textContent).toContain("dot segments");
});
