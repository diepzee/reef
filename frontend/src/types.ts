/**
 * Wire types for the `/api/*` JSON surface.
 *
 * Mirrors the dataclasses in `src/reef/context.py` (`IndexPayload`,
 * `SpaceIndex`, and the per-engram/per-attachment dicts built in
 * `build_index`) and the handler return shapes in
 * `src/reef/web/routes_api.py` (`_get_engram`, `_put_engram`, `_me`,
 * `_space_members`, `_invite`). Keep this file in lockstep with those —
 * it is the single source of truth every later task's fetch call trusts.
 */

/** A resolved wiki reference from one indexed engram to another visible engram. */
export interface EngramReference {
  space: string;
  path: string;
}

/** One engram's metadata within a space's index — no body. */
export interface EngramMeta {
  path: string;
  title: string;
  tags: string[];
  description: string;
  updated: string;
  size: number;
  version: number;
  last_editor: string | null;
  references: EngramReference[];
}

/** One stored file's metadata within a space's index. */
export interface AttachmentMeta {
  key: string;
  filename: string;
  mime: string;
  size: number;
  description: string;
  engram_path: string | null;
}

/** The map of one space: engram metadata and described files, no bodies. */
export interface SpaceIndex {
  alias: string;
  /** How many people are in it. */
  people?: number;
  version: number;
  engrams: EngramMeta[];
  attachments: AttachmentMeta[];
}

/** `GET /api/index` — the index of every space the principal may see. */
export interface IndexPayload {
  version: string;
  spaces: SpaceIndex[];
}

/** A full engram, with its body — `GET`/`PUT /api/engrams/{space}/{path}`. */
export interface Engram {
  dreaming?: { written_by: "dreaming"; date: string; source_count: number; out_of_date: boolean };
  space: string;
  path: string;
  title: string;
  tags: string[];
  body: string;
  version: number;
  updated: string;
  last_editor: string | null;
  /** The artifacts made from it; absent when there are none, and after a save. */
  artifacts?: { title: string; artifact: string }[];
}

/** One artifact in `GET /api/items`, without its source. */
export interface ArtifactMeta {
  space: string;
  artifact: string;
  artifact_kind: string;
  title: string;
  description: string;
  version: number;
  updated_at: string;
  tags?: string[];
  /** Null for one that is not in a folder. */
  folder?: { id: string; name: string; path: string } | null;
}

/** One version in `GET /api/artifacts/{space}/{id}/versions`. */
export interface ArtifactVersion {
  number: number;
  message: string;
  author: string | null;
  created_at: string;
}

/** Consent state for an artifact that keeps data (or still has data/consent after keeps_data was turned off). */
export type ArtifactDataConsent = "own" | "allowed" | "ask" | "off";

/** `data` block on `GET /api/artifacts/{space}/{id}` and `GET /api/shared/{share_id}`. */
export interface ArtifactDataState {
  consent: ArtifactDataConsent;
  may_write_shared: boolean;
  /** Unaccepted author names (null entry = deleted account); null for named shares. */
  authors: (string | null)[] | null;
}

/** `data` block on `POST /api/shared/link`. */
export interface PublicArtifactDataState {
  shows: boolean;
}

/** `GET /api/artifacts/{space}/{id}` — what an assistant made, with its source. */
export interface Artifact {
  title: string;
  description: string;
  artifact_kind: string;
  source: string;
  version: number;
  updated_at: string;
  /** Non-null when this version keeps data (`html` and `react` only). */
  data?: ArtifactDataState | null;
  /** The path of its folder; absent when it is in none. */
  folder?: string;
  /** Absent when it has none. */
  tags?: string[];
  /** Absent when no engram links to it. */
  linked_from?: { path: string; title: string }[];
  /** Absent when it names no sources. */
  based_on?: (
    | { state: "unchanged" | "changed" | "replaced"; path: string; title: string }
    | { state: "deleted" }
  )[];
}

/** What a share lets someone do. */
export type ShareLevel = "view" | "comment" | "contribute" | "edit";

/** One share in `GET /api/artifacts/{space}/{id}/shares`. */
export interface ArtifactShare {
  id: string;
  email: string | null;
  level: ShareLevel;
  version: number | null;
  expires_at: string | null;
  created_at: string;
  created_by_name: string | null;
  stopped_at: string | null;
  /** Only for public links on artifacts that keep data. */
  shows_data?: boolean;
}

/** `GET /api/artifacts/{space}/{id}/shares`. */
export interface ArtifactSharesResponse {
  shares: ArtifactShare[];
  blocked: boolean;
  may_share: boolean;
  /** True for space writers even when sharing is blocked. */
  may_write?: boolean;
}

/** One comment row returned by `GET /api/artifacts/{space}/{id}/comments` or `/api/shared/{share_id}/comments`. */
export interface ArtifactComment {
  id: string;
  thread_id: string;
  version: number;
  text: string;
  quote: string | null;
  reply_to: string | null;
  created_at: string;
  resolved_at: string | null;
  state_changed_at: string | null;
  is_mine: boolean;
  from_space: boolean;
  author_name: string | null;
  /** Present for space members when the author is an outsider. */
  author_email?: string | null;
  /** Present for space members on state changes. */
  state_changed_by_name?: string | null;
  state_changed_by_email?: string | null;
}

/** Paginated list of artifact comments (`after` cursor, oldest first). */
export interface ArtifactCommentsResponse {
  comments: ArtifactComment[];
  next: string | null;
  remaining: number;
}

/** `POST /api/artifacts/{space}/{id}/shares` — includes `url` once for a link. */
export interface CreatedArtifactShare extends ArtifactShare {
  url?: string;
}

/** One item in `GET /api/shared` — an artifact shared with the signed-in person. */
export interface SharedArtifactMeta {
  share_id: string;
  title: string;
  description: string;
  kind: string;
  version: number;
  created_at: string;
  level: ShareLevel;
}

/** `GET /api/shared/{share_id}` and `PUT /api/shared/{share_id}`. */
export interface SharedArtifact extends SharedArtifactMeta {
  source: string;
  /** Non-null when this version keeps data (`html` and `react` only). */
  data?: ArtifactDataState | null;
}

/**
 * `GET /api/me` — the logged-in person's identity.
 *
 * `avatar` is a URL to fetch the picture from, or null when they have not
 * chosen one and the UI should fall back to their initials. `view_origin` is
 * the origin serving the isolated artifact viewer, or null when the viewer is
 * off and web pages, diagrams and React components stay source-only.
 */
export interface Me {
  person_id: string;
  email: string;
  display_name: string;
  avatar: string | null;
  view_origin: string | null;
}

/** Account search controls returned by GET/PATCH /api/me/memory. */
export type MemorySetting = "priming" | "spreading" | "semantic" | "rerank" | "file_text" | "codes_first";
export interface MemorySettings {
  values: Record<MemorySetting, boolean>;
  defaults: Record<MemorySetting, boolean>;
  available: Record<MemorySetting, boolean>;
  rerank_min_engrams: number;
}

/**
 * One member of a shared space's roster.
 *
 * `email` is blanked to `""` for every viewer but the space's owner, so it is
 * not a key the UI can rely on — `person_id` is. `avatar` is a URL to fetch
 * the picture from, or null when they have chosen none and the UI should
 * fall back to their initial, exactly as `Me.avatar` works.
 */
export interface Member {
  person_id: string;
  display_name: string;
  email: string;
  avatar: string | null;
}

/** `GET /api/spaces/{space}/members` — a shared space's roster. */
export interface Members {
  members: Member[];
  owner_email: string;
  is_owner: boolean;
}

/**
 * `POST /api/spaces/{space}/invites` — the outcome of inviting an email.
 *
 * `link` and `message` are what the inviter passes on, since reef sends no
 * invitation email. Both are empty on a deployment that does not know its
 * own address.
 */
export interface InviteResult {
  space: string;
  email: string;
  already_member: boolean;
  disclosure: string;
  link: string;
  message: string;
}

/** `GET /api/invited/{space_id}` — the caller's own name for an invited space. */
export interface InvitedSpace {
  space: string;
}

/**
 * `POST /api/invites` — the outcome of inviting someone to reef itself.
 *
 * No `space` and no `disclosure`, unlike `InviteResult`: this grants sight
 * of nothing, so there is nothing to disclose. `link` and `message` are what
 * the inviter passes on, since reef sends no invitation email; `next_step`
 * says so in words, and is all there is when `link` is empty.
 */
export interface ReefInviteResult {
  email: string;
  already_known: boolean;
  invites_left: number;
  link: string;
  message: string;
  next_step: string;
}

/** `GET /api/invites` — how many reef invites the caller has left. */
export interface InviteBudget {
  invites_left: number;
  budget: number;
  window_days: number;
}

/** One line in a release's "what's new", in the words a reader uses. */
export interface Change {
  kind: "added" | "changed" | "fixed";
  text: string;
}

/** One release, as `GET /api/release-notes` reports it. */
export interface ReleaseEntry {
  version: string;
  date: string;
  changes: Change[];
}

/**
 * `GET /api/release-notes` — what shipped, and whether this reader has seen it.
 *
 * `unread` is computed by the backend. The frontend never compares versions:
 * "0.10.0" < "0.9.0" as strings, and one rule in one place is how the dot
 * and the list stay in agreement.
 */
export interface ReleaseNotesFeed {
  entries: ReleaseEntry[];
  unread: boolean;
}
