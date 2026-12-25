/** What stands in front of a file's name: the image itself, or an icon of its type. */

import { useState } from "react";

export type FileMarkType = "pdf" | "image" | "document" | "sheet" | "slides" | "text" | "other";

const PAGE = "M4 1.75h5.25L12.5 5v9.25H4a.5.5 0 0 1-.5-.5V2.25a.5.5 0 0 1 .5-.5ZM9.25 1.75V5h3.25";

const ICONS: Record<FileMarkType, React.ReactNode> = {
  pdf: (
    <>
      <path d={PAGE} />
      <path d="M5.75 9h4.5v2.75h-4.5Z" fill="currentColor" />
    </>
  ),
  image: (
    <>
      <rect x="1.75" y="2.75" width="12.5" height="10.5" rx="1" />
      <circle cx="5.25" cy="6.25" r="1" />
      <path d="m2 11.75 3.5-3 2.25 2 3-3.5 3.25 3.5" />
    </>
  ),
  document: (
    <>
      <path d={PAGE} />
      <path d="M5.75 8h4.5M5.75 11h4.5" />
    </>
  ),
  sheet: <path d="M2.75 2.75h10.5v10.5H2.75ZM2.75 6.25h10.5M2.75 9.75h10.5M6.5 2.75v10.5" />,
  slides: <path d="M1.75 2.75h12.5v8H1.75ZM8 10.75v2.5M5.25 13.25h5.5M5 8.25v-1.5M8 8.25v-3M11 8.25v-2" />,
  text: <path d="M2.75 3.75h10.5M2.75 6.75h10.5M2.75 9.75h10.5M2.75 12.75h6" />,
  other: <path d={PAGE} />,
};

export function FileMark({ type, label, picture }: {
  type: FileMarkType;
  /** The type in letters, shown when the icon is pointed at. */
  label: string;
  /** The address of a small copy of the image, when there is one. */
  picture: string | null;
}) {
  const [broken, setBroken] = useState(false);
  return (
    <span className="files-mark" title={label} aria-hidden="true">
      {picture && !broken ? (
        <img src={picture} alt="" loading="lazy" decoding="async" draggable={false} onError={() => setBroken(true)} />
      ) : (
        <svg width="16" height="16" viewBox="0 0 16 16">
          {ICONS[type]}
        </svg>
      )}
    </span>
  );
}
