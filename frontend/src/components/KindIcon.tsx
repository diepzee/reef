/** The icon of an engram or an artifact; a file has one per type, in `FileMark`. */

const ICONS = { engram: "M4 6h16M4 12h16M4 18h10", artifact: "M4 4v16h16M9 16v-5M14 16V7M19 16v-3" };

export function KindIcon({ of }: { of: keyof typeof ICONS }) {
  return (
    <span className="files-mark" aria-hidden="true">
      <svg className="side-index-icon" width="16" height="16" viewBox="0 0 24 24">
        <path d={ICONS[of]} />
      </svg>
    </span>
  );
}
