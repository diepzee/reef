/**
 * Threaded comments on an artifact, shared by `ArtifactView` (all space
 * members read; writers comment/reply/resolve/reopen) and `SharedArtifactView`
 * (live named `comment` and `edit` shares only — never shown to `view` shares
 * or public `/a` link visitors).
 *
 * Every author name, quoted passage and comment body is rendered strictly as
 * plain text, never HTML. Draft comments and replies stay mounted across tab
 * switches and report dirty state for the page's unsaved-leave warning.
 */

import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";

import { ApiError, apiGet, apiSend } from "../api";
import { MAX_COMMENT_LENGTH, isQuotePresent } from "../commentQuote";
import { relativeTime } from "../relativeTime";
import type { ArtifactComment, ArtifactCommentsResponse } from "../types";

export interface ArtifactCommentsProps {
  commentsUrl: string;
  currentVersion: number;
  currentSource: string;
  mayComment: boolean;
  isShared?: boolean;
  pendingQuote: string | null;
  onClearPendingQuote: () => void;
  focusRequest?: number;
  onDirtyChange?: (dirty: boolean) => void;
  onVersionConflict?: () => void;
}

export interface CommentThread {
  threadId: string;
  root: ArtifactComment;
  replies: ArtifactComment[];
  resolved: boolean;
}

interface ThreadStateResponse {
  thread_id?: string;
  resolved_at?: string | null;
  state_changed_at?: string | null;
  state_changed_by_name?: string | null;
  state_changed_by_email?: string | null;
  comments?: ArtifactComment[];
}

export function displayAuthor(name: string | null | undefined): string {
  const trimmed = name?.trim();
  return trimmed ? trimmed : "Someone who left";
}

/** Group flat oldest-first comments into threads while preserving thread order. */
export function groupCommentThreads(comments: ArtifactComment[]): CommentThread[] {
  const byThread = new Map<string, ArtifactComment[]>();
  for (const comment of comments) {
    const key = comment.thread_id || comment.id;
    const list = byThread.get(key);
    if (list) list.push(comment);
    else byThread.set(key, [comment]);
  }
  const threads: CommentThread[] = [];
  for (const [threadId, items] of byThread) {
    const rootIndex = items.findIndex((c) => c.reply_to === null || c.id === threadId);
    const root = items[rootIndex >= 0 ? rootIndex : 0]!;
    const replies = items.filter((c) => c.id !== root.id);
    threads.push({
      threadId,
      root,
      replies,
      resolved: root.resolved_at !== null,
    });
  }
  return threads;
}

function mergeComments(existing: ArtifactComment[], incoming: ArtifactComment[]): ArtifactComment[] {
  if (incoming.length === 0) return existing;
  const byId = new Map<string, number>();
  const next = existing.slice();
  for (let i = 0; i < next.length; i += 1) byId.set(next[i]!.id, i);
  for (const item of incoming) {
    const idx = byId.get(item.id);
    if (idx !== undefined) next[idx] = item;
    else {
      byId.set(item.id, next.length);
      next.push(item);
    }
  }
  return next;
}

function stripSentText(current: string, sentRaw: string, sentTrimmed: string): string {
  if (current === sentRaw) return "";
  if (current.startsWith(sentRaw)) {
    return current.slice(sentRaw.length).replace(/^\s+/, "");
  }
  const idx = current.indexOf(sentTrimmed);
  if (idx >= 0 && current.slice(0, idx).trim() === "") {
    return (current.slice(0, idx) + current.slice(idx + sentTrimmed.length)).replace(/^\s+/, "");
  }
  return current;
}

function describeLoadError(failure: unknown, isShared: boolean): string {
  if (failure instanceof ApiError && failure.status === 404) {
    return isShared
      ? "This share is no longer available. It may have been stopped, or it has ended."
      : "Comments could not be loaded because this artifact is no longer available.";
  }
  return "Reef could not load comments right now. Check your connection and try again.";
}

function describeWriteError(
  failure: unknown,
  isShared: boolean,
  kind: "post" | "state",
): string {
  const keepNote = kind === "post" ? " Your text is still here." : "";
  if (failure instanceof ApiError) {
    if (failure.status === 404) {
      return isShared
        ? `This share is no longer available. It may have been stopped, or it has ended.${keepNote}`
        : `You can no longer change comments on this artifact.${keepNote}`;
    }
    if (failure.status === 429) {
      return `${failure.detail || "You have posted too many comments on this artifact right now. Try again later."}${keepNote}`;
    }
    if (failure.status === 409) {
      if (failure.code === "version_conflict") {
        return (
          failure.detail ||
          "A newer version of this artifact was saved. The page has been updated; your comment is still here."
        );
      }
      return `${failure.detail || "This artifact has reached its comment limit."}${keepNote}`;
    }
    if (failure.status === 400) {
      return `${failure.detail || "That comment could not be saved. Check the text and try again."}${keepNote}`;
    }
    if (failure.status >= 500) {
      return `Reef could not save your comment right now. Check your connection and try again.${keepNote}`;
    }
    if (failure.detail) return `${failure.detail}${keepNote}`;
  }
  return `Reef could not reach the server right now. Check your connection and try again.${keepNote}`;
}

export function ArtifactComments({
  commentsUrl,
  currentVersion,
  currentSource,
  mayComment,
  isShared = false,
  pendingQuote,
  onClearPendingQuote,
  focusRequest = 0,
  onDirtyChange,
  onVersionConflict,
}: ArtifactCommentsProps) {
  const [comments, setComments] = useState<ArtifactComment[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [remaining, setRemaining] = useState(0);
  const [loaded, setLoaded] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [moreError, setMoreError] = useState<string | null>(null);

  const [draft, setDraft] = useState("");
  const [posting, setPosting] = useState(false);
  const [postError, setPostError] = useState<string | null>(null);

  const [openReplyFor, setOpenReplyFor] = useState<Record<string, boolean>>({});
  const [replyDrafts, setReplyDrafts] = useState<Record<string, string>>({});
  const [replyBusy, setReplyBusy] = useState<Record<string, boolean>>({});
  const [threadErrors, setThreadErrors] = useState<Record<string, string | null>>({});
  const [stateBusy, setStateBusy] = useState<Record<string, boolean>>({});

  const composerRef = useRef<HTMLTextAreaElement | null>(null);
  const pendingQuoteRef = useRef(pendingQuote);
  pendingQuoteRef.current = pendingQuote;
  const replyDraftsRef = useRef(replyDrafts);
  replyDraftsRef.current = replyDrafts;

  const loadInitial = useCallback(() => {
    setLoadError(null);
    return Promise.resolve()
      .then(() => apiGet<ArtifactCommentsResponse>(commentsUrl))
      .then((res) => {
        setComments(Array.isArray(res?.comments) ? res.comments : []);
        setNextCursor(res?.next ?? null);
        setRemaining(typeof res?.remaining === "number" ? res.remaining : 0);
        setLoaded(true);
        setLoadError(null);
      })
      .catch((failure: unknown) => {
        setLoadError(describeLoadError(failure, isShared));
      });
  }, [commentsUrl, isShared]);

  useEffect(() => {
    void loadInitial();
  }, [loadInitial]);

  useEffect(() => {
    if (focusRequest > 0) {
      composerRef.current?.focus();
      composerRef.current?.scrollIntoView?.({ block: "nearest" });
    }
  }, [focusRequest]);

  const hasDraft =
    draft.trim().length > 0 ||
    Object.values(replyDrafts).some((text) => text.trim().length > 0);

  useEffect(() => {
    onDirtyChange?.(hasDraft);
  }, [hasDraft, onDirtyChange]);

  useEffect(() => {
    return () => {
      onDirtyChange?.(false);
    };
  }, [onDirtyChange]);

  const threads = useMemo(() => groupCommentThreads(comments), [comments]);
  const openThreads = useMemo(() => threads.filter((t) => !t.resolved), [threads]);
  const resolvedThreads = useMemo(() => threads.filter((t) => t.resolved), [threads]);

  async function loadMore() {
    if (!nextCursor || loadingMore) return;
    setLoadingMore(true);
    setMoreError(null);
    try {
      const sep = commentsUrl.includes("?") ? "&" : "?";
      const res = await apiGet<ArtifactCommentsResponse>(
        `${commentsUrl}${sep}after=${encodeURIComponent(nextCursor)}`,
      );
      setComments((prev) => mergeComments(prev, Array.isArray(res?.comments) ? res.comments : []));
      setNextCursor(res?.next ?? null);
      setRemaining(typeof res?.remaining === "number" ? res.remaining : 0);
    } catch (failure) {
      setMoreError(describeLoadError(failure, isShared));
    } finally {
      setLoadingMore(false);
    }
  }

  async function submitNew(event: FormEvent) {
    event.preventDefault();
    const sentRaw = draft;
    const text = sentRaw.trim();
    const sentQuote = pendingQuote;
    if (!text) return;
    if (text.length > MAX_COMMENT_LENGTH) {
      setPostError(`Comments can be at most ${MAX_COMMENT_LENGTH} characters. Your text is still here.`);
      return;
    }
    setPosting(true);
    setPostError(null);
    try {
      const created = await apiSend<ArtifactComment>("POST", commentsUrl, {
        version: currentVersion,
        text,
        quote: sentQuote,
        reply_to: null,
      });
      if (created && created.id) {
        setComments((prev) => mergeComments(prev, [created]));
      }
      setDraft((cur) => stripSentText(cur, sentRaw, text));
      if (pendingQuoteRef.current === sentQuote) {
        onClearPendingQuote();
      }
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 409 && failure.code === "version_conflict") {
        onVersionConflict?.();
      }
      setPostError(describeWriteError(failure, isShared, "post"));
    } finally {
      setPosting(false);
    }
  }

  async function submitReply(event: FormEvent, thread: CommentThread) {
    event.preventDefault();
    const sentRaw = replyDrafts[thread.threadId] ?? "";
    const text = sentRaw.trim();
    if (!text) return;
    if (text.length > MAX_COMMENT_LENGTH) {
      setThreadErrors((prev) => ({
        ...prev,
        [thread.threadId]: `Replies can be at most ${MAX_COMMENT_LENGTH} characters. Your text is still here.`,
      }));
      return;
    }
    setReplyBusy((prev) => ({ ...prev, [thread.threadId]: true }));
    setThreadErrors((prev) => ({ ...prev, [thread.threadId]: null }));
    try {
      const created = await apiSend<ArtifactComment>("POST", commentsUrl, {
        version: thread.root.version,
        text,
        quote: null,
        reply_to: thread.root.id,
      });
      if (created && created.id) {
        setComments((prev) => mergeComments(prev, [created]));
      }
      const remainingReply = stripSentText(
        replyDraftsRef.current[thread.threadId] ?? "",
        sentRaw,
        text,
      );
      setReplyDrafts((prev) => ({
        ...prev,
        [thread.threadId]: stripSentText(prev[thread.threadId] ?? "", sentRaw, text),
      }));
      if (!remainingReply) {
        setOpenReplyFor((prev) => ({ ...prev, [thread.threadId]: false }));
      }
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 409 && failure.code === "version_conflict") {
        onVersionConflict?.();
      }
      setThreadErrors((prev) => ({
        ...prev,
        [thread.threadId]: describeWriteError(failure, isShared, "post"),
      }));
    } finally {
      setReplyBusy((prev) => ({ ...prev, [thread.threadId]: false }));
    }
  }

  async function changeState(thread: CommentThread, action: "resolve" | "reopen") {
    setStateBusy((prev) => ({ ...prev, [thread.threadId]: true }));
    setThreadErrors((prev) => ({ ...prev, [thread.threadId]: null }));
    try {
      const patch = await apiSend<ThreadStateResponse>(
        "POST",
        `${commentsUrl}/${encodeURIComponent(thread.root.id)}/${action}`,
        {},
      );
      if (patch && Array.isArray(patch.comments)) {
        setComments((prev) => mergeComments(prev, patch.comments!));
      } else {
        const nextResolvedAt =
          patch && "resolved_at" in patch
            ? (patch.resolved_at ?? null)
            : action === "resolve"
              ? new Date().toISOString()
              : null;
        const nextStateChangedAt =
          patch && "state_changed_at" in patch ? (patch.state_changed_at ?? null) : undefined;
        setComments((prev) =>
          prev.map((c) =>
            (c.thread_id || c.id) === thread.threadId
              ? {
                  ...c,
                  resolved_at: nextResolvedAt,
                  state_changed_at:
                    nextStateChangedAt !== undefined ? nextStateChangedAt : c.state_changed_at,
                  state_changed_by_name:
                    patch && "state_changed_by_name" in patch
                      ? patch.state_changed_by_name
                      : c.state_changed_by_name,
                  state_changed_by_email:
                    patch && "state_changed_by_email" in patch
                      ? patch.state_changed_by_email
                      : c.state_changed_by_email,
                }
              : c,
          ),
        );
      }
    } catch (failure) {
      setThreadErrors((prev) => ({
        ...prev,
        [thread.threadId]: describeWriteError(failure, isShared, "state"),
      }));
    } finally {
      setStateBusy((prev) => ({ ...prev, [thread.threadId]: false }));
    }
  }

  function renderThread(thread: CommentThread) {
    const quoteMissing = !isQuotePresent(thread.root.quote, currentSource);
    const items = [thread.root, ...thread.replies];
    const isReplying = Boolean(openReplyFor[thread.threadId]);
    const replyText = replyDrafts[thread.threadId] ?? "";
    const busyState = Boolean(stateBusy[thread.threadId]);
    const busyReply = Boolean(replyBusy[thread.threadId]);
    const threadError = threadErrors[thread.threadId];

    return (
      <li key={thread.threadId} className="comment-thread">
        <div className="comment-thread-head">
          {thread.root.version !== currentVersion && (
            <span className="comment-version">On v{thread.root.version}</span>
          )}
          {thread.resolved && thread.root.resolved_at && (
            <span className="comment-resolved-meta">
              Resolved {relativeTime(thread.root.resolved_at)}
              {thread.root.state_changed_by_name && ` by ${thread.root.state_changed_by_name}`}
            </span>
          )}
        </div>

        {thread.root.quote && (
          <div className="comment-quote-wrap">
            <blockquote className="comment-quote">{thread.root.quote}</blockquote>
            {quoteMissing && (
              <p className="comment-missing-quote">
                This passage is no longer in this version.
              </p>
            )}
          </div>
        )}

        <ul className="comment-messages">
          {items.map((item) => (
            <li key={item.id} className="comment-item">
              <div className="comment-meta">
                <span className="comment-author">{displayAuthor(item.author_name)}</span>
                {!item.from_space && item.author_email && (
                  <span className="comment-email">{item.author_email}</span>
                )}
                <span className="comment-when">{relativeTime(item.created_at)}</span>
              </div>
              <p className="comment-body">{item.text}</p>
            </li>
          ))}
        </ul>

        {threadError && (
          <div className="notice comment-error" role="alert">
            {threadError}
          </div>
        )}

        {mayComment && (
          <div className="comment-thread-actions">
            <button
              type="button"
              onClick={() =>
                setOpenReplyFor((prev) => ({
                  ...prev,
                  [thread.threadId]: !prev[thread.threadId],
                }))
              }
            >
              {isReplying ? "Cancel reply" : "Reply"}
            </button>
            {thread.resolved ? (
              <button
                type="button"
                disabled={busyState}
                onClick={() => void changeState(thread, "reopen")}
              >
                {busyState ? "Reopening…" : "Reopen"}
              </button>
            ) : (
              <button
                type="button"
                disabled={busyState}
                onClick={() => void changeState(thread, "resolve")}
              >
                {busyState ? "Resolving…" : "Resolve"}
              </button>
            )}
          </div>
        )}

        {mayComment && isReplying && (
          <form className="comment-reply-form" onSubmit={(event) => void submitReply(event, thread)}>
            <textarea
              aria-label={`Reply to ${displayAuthor(thread.root.author_name)}`}
              className="ed-input comment-textarea"
              rows={3}
              placeholder="Write a reply…"
              value={replyText}
              onChange={(event) =>
                setReplyDrafts((prev) => ({ ...prev, [thread.threadId]: event.target.value }))
              }
            />
            <div className="comment-form-bar">
              <button
                type="submit"
                disabled={busyReply || !replyText.trim() || replyText.trim().length > MAX_COMMENT_LENGTH}
              >
                {busyReply ? "Posting…" : "Post reply"}
              </button>
              {replyText.length > MAX_COMMENT_LENGTH - 200 && (
                <span className="muted comment-count">
                  {replyText.trim().length} / {MAX_COMMENT_LENGTH}
                </span>
              )}
            </div>
          </form>
        )}
      </li>
    );
  }

  return (
    <section className="artifact-comments" aria-label="Comments">
      <h2>
        Comments
        {loaded && openThreads.length > 0 && ` (${openThreads.length})`}
      </h2>

      {loadError && !loaded && (
        <div className="notice" role="alert">
          <p>{loadError}</p>
          {!loadError.includes("no longer available") && (
            <button type="button" onClick={() => void loadInitial()}>
              Try again
            </button>
          )}
        </div>
      )}

      {!loaded && !loadError && <p className="muted">Loading comments…</p>}

      {mayComment && (
        <form className="comment-composer" onSubmit={(event) => void submitNew(event)}>
          {pendingQuote && (
            <div className="comment-pending-quote">
              <blockquote className="comment-quote">{pendingQuote}</blockquote>
              <button type="button" onClick={onClearPendingQuote}>
                Clear passage
              </button>
            </div>
          )}
          <textarea
            ref={composerRef}
            aria-label="Add a comment"
            className="ed-input comment-textarea"
            rows={3}
            placeholder={pendingQuote ? "Comment on this passage…" : "Add a comment…"}
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
          />
          {postError && (
            <div className="notice comment-error" role="alert">
              {postError}
            </div>
          )}
          <div className="comment-form-bar">
            <button
              type="submit"
              disabled={posting || !draft.trim() || draft.trim().length > MAX_COMMENT_LENGTH}
            >
              {posting ? "Posting…" : "Comment"}
            </button>
            {draft.length > MAX_COMMENT_LENGTH - 200 && (
              <span className="muted comment-count">
                {draft.trim().length} / {MAX_COMMENT_LENGTH}
              </span>
            )}
          </div>
        </form>
      )}

      {loaded && openThreads.length === 0 && resolvedThreads.length === 0 && (
        <p className="muted">No comments yet.</p>
      )}

      {openThreads.length > 0 && (
        <ul className="comment-thread-list">{openThreads.map(renderThread)}</ul>
      )}

      {resolvedThreads.length > 0 && (
        <details className="resolved-comments">
          <summary>Resolved ({resolvedThreads.length})</summary>
          <ul className="comment-thread-list">{resolvedThreads.map(renderThread)}</ul>
        </details>
      )}

      {moreError && (
        <div className="notice comment-error" role="alert">
          {moreError}
        </div>
      )}

      {nextCursor !== null && (
        <div className="comment-more">
          <button type="button" disabled={loadingMore} onClick={() => void loadMore()}>
            {loadingMore
              ? "Loading…"
              : remaining > 0
                ? `Load more comments (${remaining} left)`
                : "Load more comments"}
          </button>
        </div>
      )}
    </section>
  );
}
