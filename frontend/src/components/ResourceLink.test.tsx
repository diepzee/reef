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

test("unsafe stored note and file names remain visible without a request URL", () => {
  render(<MemoryRouter>
    <ResourceLink space="team" path="a/../note.md">Legacy note</ResourceLink>
    <ResourceLink kind="files" space="team" path="a/./file.txt">Legacy file</ResourceLink>
  </MemoryRouter>);
  for (const label of ["Legacy note", "Legacy file"]) {
    const link = screen.getByText(label);
    expect(link.getAttribute("href")).toBeNull();
    expect(link.getAttribute("aria-disabled")).toBe("true");
    expect(link.textContent).toContain("dot segments");
  }
});

test("file download URLs preserve literal names after browser parsing", () => {
  const path = "folder/vraag?#:%2F\\.txt";
  render(<ResourceLink kind="files" space="team" path={path}>Local file</ResourceLink>);
  const link = screen.getByRole("link", { name: "Local file" }) as HTMLAnchorElement;
  const url = new URL(link.href);
  expect(decodeURIComponent(url.pathname)).toBe(`/api/files/team/${path}`);
  expect(url.search).toBe("");
  expect(url.hash).toBe("");
});
