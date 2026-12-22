import { Link, type LinkProps } from "react-router-dom";
import { engramUrl, resourceApiUrl } from "../resourceUrls";

type Props = Omit<LinkProps, "to"> & {
  space: string;
  path: string;
  kind?: "engram" | "e" | "files";
  svg?: boolean;
};

/** Stored names can predate validation. Leave unsafe names visible, without a URL. */
export function ResourceLink({ space, path, kind = "engram", svg, children, ...props }: Props) {
  let url: string;
  try {
    url = kind === "files" ? resourceApiUrl("files", space, path) : engramUrl(space, path, kind);
  } catch (error) {
    const reason = error instanceof URIError
      ? "Cannot open this name in the web app: invalid URL encoding."
      : (error as Error).message;
    return <a {...props} aria-disabled="true" title={reason} onClick={(event) => event.preventDefault()}>
      {children}
      {svg ? <title>{reason}</title> : <span className="muted"> ({reason})</span>}
    </a>;
  }
  return kind === "files"
    ? <a {...props} href={url}>{children}</a>
    : <Link {...props} to={url}>{children}</Link>;
}
