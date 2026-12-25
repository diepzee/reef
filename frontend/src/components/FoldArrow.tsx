/** The arrow that folds a part of the sidebar open or shut. */
export function FoldArrow({ name, open, toggle }: { name: string; open: boolean; toggle: () => void }) {
  return (
    <button
      type="button"
      className="side-twist"
      aria-expanded={open}
      aria-label={`${open ? "Collapse" : "Expand"} ${name}`}
      onClick={toggle}
    >
      <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
        <path d="M4.5 2.5 8 6l-3.5 3.5" />
      </svg>
    </button>
  );
}
