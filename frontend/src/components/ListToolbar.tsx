/** The one row of controls above the engrams, the files or the artifacts, and the heading of a group. */

import type { ReactNode } from "react";

import { Menu, MenuCaret, MenuGroup, MenuItem } from "./Menu";

export interface Choice {
  value: string;
  label: string;
  count?: number;
}

/** One thing to choose: what is chosen, from what, and what happens then. */
export interface Choosing {
  value: string;
  choices: ReadonlyArray<Choice>;
  choose: (value: string) => void;
}

function Choices({ of }: { of: Choosing }) {
  return of.choices.map((choice) => (
    <MenuItem
      key={choice.value}
      label={choice.label}
      count={choice.count}
      checked={of.value === choice.value}
      onSelect={() => of.choose(choice.value)}
    />
  ));
}

/** A filter shows its choice in its own button; its first choice is "all". */
function Filter({ name, of }: { name: string; of: Choosing }) {
  const chosen = of.value ? of.choices.find((choice) => choice.value === of.value) : undefined;
  return (
    <Menu
      name={chosen ? `${name}: ${chosen.label}` : name}
      label={<><span className="menu-button-text">{chosen?.label ?? name}</span><MenuCaret /></>}
      active={Boolean(chosen)}
      align="right"
    >
      <Choices of={of} />
    </Menu>
  );
}

export function ListToolbar({ what, query, search, type, space, sort, group, folding, clear }: {
  what: "engrams" | "files" | "artifacts";
  query: string;
  search: (query: string) => void;
  /** Absent when there is only one type, or one space. */
  type?: Choosing;
  space?: Choosing;
  sort: Choosing;
  group: Choosing;
  /** Fold or unfold every group; absent when there is nothing to fold. */
  folding?: { folded: boolean; toggle: () => void };
  /** Drop the search and the filters; absent when there are none. */
  clear?: () => void;
}) {
  return (
    <div className="list-toolbar" role="group" aria-label={`Search and arrange ${what}`}>
      <div className="list-search">
        <svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true">
          <circle cx="7" cy="7" r="4.75" />
          <path d="m10.75 10.75 3 3" />
        </svg>
        <input
          type="search"
          aria-label={`Search ${what}`}
          placeholder={`Search ${what}`}
          value={query}
          onChange={(event) => search(event.target.value)}
        />
      </div>
      <div className="list-menus">
        {clear && (
          <button type="button" className="menu-button" onClick={clear}>
            Clear filters
          </button>
        )}
        {type && <Filter name="Type" of={type} />}
        {space && <Filter name="Space" of={space} />}
        <Menu name="View" label={<>View<MenuCaret /></>} align="right">
          <MenuGroup label="Sort by"><Choices of={sort} /></MenuGroup>
          <MenuGroup label="Group by"><Choices of={group} /></MenuGroup>
          {folding && (
            <MenuGroup label="Groups">
              <MenuItem label={folding.folded ? "Unfold all" : "Fold all"} onSelect={folding.toggle} />
            </MenuGroup>
          )}
        </Menu>
      </div>
    </div>
  );
}

/** Rows under a light heading that folds them away; without a label, only the rows. */
export function ListGroup({ label, folded, toggle, aside, children }: {
  label: string;
  folded: boolean;
  toggle: () => void;
  aside?: ReactNode;
  children: ReactNode;
}) {
  if (!label) return <section>{children}</section>;
  return (
    <section className="list-group">
      <div className="list-group-head">
        <h2>
          <button type="button" aria-expanded={!folded} onClick={toggle}>
            <svg className="list-chevron" width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
              <path d="M4.5 2.5 8 6l-3.5 3.5" />
            </svg>
            {label}
          </button>
        </h2>
        {aside}
      </div>
      {!folded && children}
    </section>
  );
}
