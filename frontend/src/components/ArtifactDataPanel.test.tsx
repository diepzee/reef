/** Consent question, reader controls, erase confirmation, and version-conflict banner for artifacts that keep data. */

import { afterEach, describe, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

import type { ArtifactDataState } from "../types";
import { ArtifactDataBar, ArtifactDataQuestion } from "./ArtifactDataPanel";

afterEach(cleanup);

describe("ArtifactDataQuestion", () => {
  test("shows exact member wording with authors list and calls Allow / Show without saving", async () => {
    const onAllow = mock(() => Promise.resolve());
    const onWithoutSaving = mock(() => {});

    render(
      <ArtifactDataQuestion
        authors={["Alice"]}
        isShared={false}
        onAllow={onAllow}
        onWithoutSaving={onWithoutSaving}
      />,
    );

    expect(
      screen.getByText(
        "This artifact can remember what you enter. It was made or changed by Alice. In Chrome and Safari, a dishonest maker could receive what you enter. Allow it?",
      ),
    ).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Show without saving" }));
    expect(onWithoutSaving).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "Allow" }));
    await waitFor(() => expect(onAllow).toHaveBeenCalledTimes(1));
  });

  test("formats multiple authors, deleted accounts as someone who left, and named shares as somebody else", () => {
    const { rerender } = render(
      <ArtifactDataQuestion
        authors={["Alice", "Bob", null]}
        isShared={false}
        onAllow={async () => {}}
        onWithoutSaving={() => {}}
      />,
    );
    expect(
      screen.getByText(
        "This artifact can remember what you enter. It was made or changed by Alice, Bob and someone who left. In Chrome and Safari, a dishonest maker could receive what you enter. Allow it?",
      ),
    ).toBeTruthy();

    rerender(
      <ArtifactDataQuestion
        authors={[null]}
        isShared={false}
        onAllow={async () => {}}
        onWithoutSaving={() => {}}
      />,
    );
    expect(
      screen.getByText(
        "This artifact can remember what you enter. It was made or changed by someone who left. In Chrome and Safari, a dishonest maker could receive what you enter. Allow it?",
      ),
    ).toBeTruthy();

    rerender(
      <ArtifactDataQuestion
        authors={null}
        isShared={true}
        onAllow={async () => {}}
        onWithoutSaving={() => {}}
      />,
    );
    expect(
      screen.getByText(
        "This artifact can remember what you enter. It was made or changed by somebody else. In Chrome and Safari, a dishonest maker could receive what you enter. Allow it?",
      ),
    ).toBeTruthy();
  });

  test("renders author names as plain text, never HTML", () => {
    const { container } = render(
      <ArtifactDataQuestion
        authors={["<img src=x onerror=alert(1)>"]}
        isShared={false}
        onAllow={async () => {}}
        onWithoutSaving={() => {}}
      />,
    );
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toContain("made or changed by <img src=x onerror=alert(1)>.");
  });
});

describe("ArtifactDataBar", () => {
  const baseData: ArtifactDataState = {
    consent: "allowed",
    may_write_shared: true,
    authors: [],
  };

  test("shows data status, Erase my data, Erase shared data (with confirm), and Stop allowing", async () => {
    const onEraseMine = mock(() => Promise.resolve());
    const onEraseShared = mock(() => Promise.resolve());
    const onStopAllowing = mock(() => Promise.resolve());

    render(
      <ArtifactDataBar
        data={baseData}
        withoutSaving={false}
        versionConflict={false}
        onAllow={async () => {}}
        onStopAllowing={onStopAllowing}
        onEraseMine={onEraseMine}
        onEraseShared={onEraseShared}
        onReload={() => {}}
      />,
    );

    expect(screen.getByText(/This artifact keeps data\..*shared entries/i)).toBeTruthy();

    // Erase my data confirms first.
    fireEvent.click(screen.getByRole("button", { name: "Erase my data" }));
    expect(onEraseMine).toHaveBeenCalledTimes(0);
    fireEvent.click(screen.getByRole("button", { name: "Erase my data now" }));
    await waitFor(() => expect(onEraseMine).toHaveBeenCalledTimes(1));

    // Erase shared data confirms first.
    fireEvent.click(screen.getByRole("button", { name: "Erase shared data" }));
    expect(onEraseShared).toHaveBeenCalledTimes(0);
    fireEvent.click(screen.getByRole("button", { name: "Erase shared data now" }));
    await waitFor(() => expect(onEraseShared).toHaveBeenCalledTimes(1));

    // Stop allowing calls directly.
    fireEvent.click(screen.getByRole("button", { name: "Stop allowing" }));
    await waitFor(() => expect(onStopAllowing).toHaveBeenCalledTimes(1));
  });

  test("hides Erase shared data when may_write_shared is false and hides Stop allowing for own", () => {
    render(
      <ArtifactDataBar
        data={{ consent: "own", may_write_shared: false, authors: [] }}
        withoutSaving={false}
        versionConflict={false}
        onAllow={async () => {}}
        onStopAllowing={async () => {}}
        onEraseMine={async () => {}}
        onEraseShared={async () => {}}
        onReload={() => {}}
      />,
    );
    expect(screen.getByRole("button", { name: "Erase my data" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Erase shared data" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Stop allowing" })).toBeNull();
  });

  test("consent off shows only the controls and says this version does not keep data", () => {
    render(
      <ArtifactDataBar
        data={{ consent: "off", may_write_shared: true, authors: [] }}
        withoutSaving={false}
        versionConflict={false}
        onAllow={async () => {}}
        onStopAllowing={async () => {}}
        onEraseMine={async () => {}}
        onEraseShared={async () => {}}
        onReload={() => {}}
      />,
    );
    expect(screen.getByText(/This version does not keep data/i)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Erase my data" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Erase shared data" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Stop allowing" })).toBeTruthy();
  });

  test("shows exact notice when showing without saving and offers Reload on version conflict", async () => {
    const onReload = mock(() => {});
    const onAllow = mock(() => Promise.resolve());

    render(
      <ArtifactDataBar
        data={{ consent: "ask", may_write_shared: false, authors: ["Alice"] }}
        withoutSaving={true}
        versionConflict={true}
        onAllow={onAllow}
        onStopAllowing={async () => {}}
        onEraseMine={async () => {}}
        onEraseShared={async () => {}}
        onReload={onReload}
      />,
    );

    expect(
      screen.getByText("Nothing is saved. Do not enter anything private."),
    ).toBeTruthy();
    expect(screen.getByText(/newer version/i)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Reload" }));
    expect(onReload).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "Allow saving" }));
    await waitFor(() => expect(onAllow).toHaveBeenCalledTimes(1));
  });
});
