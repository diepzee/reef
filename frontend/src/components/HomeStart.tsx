/** What Home starts with: news, what is used most, the conversations and two numbers. */

import { createContext, Fragment, useContext, useEffect, useRef, type ReactNode } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";

import {
  assistantOf, captionOf, counted, dreamtOf, keyOf, nameOf, whenOf, type HomeData, type Thing, type Thread,
} from "../home";
import { artifactUrl, encodeSpace } from "../resourceUrls";
import { KindMark } from "./GraphFilterBar";
import { ResourceLink } from "./ResourceLink";

/** How many conversations stand here before somebody asks for earlier ones. */
const THREADS = 6;
/** How many things of a conversation stand here before somebody asks for more. */
const ITEMS = 4;
/** The longest name in a sentence; the whole name shows on hover. */
const IN_SENTENCE = 45;
/** The size of the mark of the most used thing, in pixels. */
const MARK = 30;

const KIND_NAMES = { engram: "Engram", artifact: "Artifact", file: "File" };
export type HomeFile = Extract<Thing, { kind: "file" }>;
const FileAction = createContext<{
  open: (file: HomeFile, trigger: HTMLButtonElement) => void;
  selected?: HomeFile;
} | null>(null);

function ThingLink({ thing, className, children }: { thing: Thing; className?: string; children: ReactNode }) {
  const action = useContext(FileAction);
  const shared = { className, title: nameOf(thing) };
  switch (thing.kind) {
    case "engram":
      return <ResourceLink space={thing.space} path={thing.path} {...shared}>{children}</ResourceLink>;
    case "artifact":
      return <Link to={artifactUrl(thing.space, thing.id)} {...shared}>{children}</Link>;
    case "file":
      return (
        <button type="button" {...shared} className={`${className ?? ""} home-file`}
          aria-expanded={action?.selected?.space === thing.space && action?.selected?.key === thing.key}
          aria-controls={action?.selected?.space === thing.space && action?.selected?.key === thing.key ? "file-preview" : undefined}
          onClick={event => action?.open(thing, event.currentTarget)}>
          {children}
        </button>
      );
  }
}

/** A mark, a name and a few words: all of it is one link. */
function Tile({ thing, size, note }: { thing: Thing; size: number; note: string | null }) {
  return (
    <ThingLink thing={thing} className="home-thing">
      <span className="home-mark"><KindMark kind={thing.kind} size={size} /></span>
      <span className="home-text">
        <span className="home-name"><span className="sr-only">{KIND_NAMES[thing.kind]}: </span>{nameOf(thing)}</span>
        {note && <span className="home-note"><span className="sr-only">, </span>{note}</span>}
      </span>
    </ThingLink>
  );
}

function News({ news }: { news: HomeData["news"] }) {
  /** Each its subject, which a capital may have to start, and the rest. */
  const sentences: [subject: string, rest: ReactNode][] = news.changes.map(({ author, space, things, more }) => [
    author ?? "somebody",
    <>
      {" "}changed{" "}
      {things.map((thing, at) => {
        const name = nameOf(thing);
        const last = at === things.length - 1 && !more;
        return (
          <Fragment key={keyOf(thing)}>
            {at > 0 && (last ? " and " : ", ")}
            <ThingLink thing={thing}>{name.length > IN_SENTENCE ? `${name.slice(0, IN_SENTENCE).trimEnd()}…` : name}</ThingLink>
          </Fragment>
        );
      })}
      {more > 0 && ` and ${more} more`} in <Link to={`/s/${encodeSpace(space)}`}>{space}</Link>.
    </>,
  ]);
  if (news.more > 0) sentences.push([counted(news.more, "other thing"), " changed too."]);
  if (news.dreams) {
    sentences.push([
      news.dreams.count === 1 ? "a dream" : counted(news.dreams.count, "dream"),
      <> <Link to="/dreams">{dreamtOf(news.dreams.changes)}</Link>.</>,
    ]);
  }
  if (sentences.length === 0) return null;
  return (
    <p className="home-news">
      {news.week ? "This week," : "Since yesterday,"}
      {sentences.map(([subject, rest], at) => (
        <Fragment key={at}> {at > 0 ? subject.charAt(0).toUpperCase() + subject.slice(1) : subject}{rest}</Fragment>
      ))}
    </p>
  );
}

function Often({ things }: { things: HomeData["often"] }) {
  if (things.length === 0) return null;
  const most = things[0]!.uses;
  return (
    <section className="home-often" aria-labelledby="home-often">
      <h2 id="home-often">You keep coming back to</h2>
      <ul>
        {things.map((thing) => (
          <li key={keyOf(thing)}>
            {/* The surface of a mark follows how often the thing is used. */}
            <Tile
              thing={thing}
              size={Math.max(12, Math.round(MARK * Math.sqrt(thing.uses / most)))}
              note={`${thing.uses} times in 30 days`}
            />
          </li>
        ))}
      </ul>
    </section>
  );
}

/**
 * What somebody opened on Home. The browser keeps it with the page, so it is
 * still open after Back.
 *
 * @returns whether it is open, whether that was just now, and how to open it
 */
function useOpened(what: string): [open: boolean, justNow: boolean, show: () => void] {
  const { state } = useLocation();
  const [, setParams] = useSearchParams();
  const clicked = useRef(false);
  const opened: string[] = state?.opened ?? [];
  return [opened.includes(what), clicked.current, () => {
    clicked.current = true;
    setParams((now) => now, { replace: true, state: { opened: [...opened, what] } });
  }];
}

function Conversation({ thread, id }: { thread: Thread; id: string }) {
  const [open, justNow, show] = useOpened(thread.at);
  const list = useRef<HTMLUListElement>(null);
  // The button is gone then, so what it opened gets the keys.
  useEffect(() => {
    if (open && justNow) list.current?.querySelectorAll<HTMLElement>("a, button")[ITEMS]?.focus();
  }, [open, justNow]);
  const more = thread.items.length - ITEMS;
  const who = assistantOf(thread);
  const when = whenOf(thread.at);
  return (
    <li className="home-thread">
      <h3 id={id}>{who} <span className="home-note">{when}</span></h3>
      <div>
        <p className="home-caption">{captionOf(thread)}</p>
        <ul ref={list} className={`home-line ${open ? "open" : ""}`} aria-labelledby={id}>
          {(open ? thread.items : thread.items.slice(0, ITEMS)).map((item) => (
            <li key={keyOf(item)}><Tile thing={item} size={18} note={item.change} /></li>
          ))}
          {!open && more > 0 && (
            <li>
              <button type="button" className="home-more" aria-label={`+${more} more from ${who}, ${when}`} onClick={show}>
                +{more} more
              </button>
            </li>
          )}
        </ul>
      </div>
    </li>
  );
}

function Threads({ threads }: { threads: Thread[] }) {
  const [all, justNow, show] = useOpened("earlier");
  const list = useRef<HTMLUListElement>(null);
  useEffect(() => {
    if (all && justNow) list.current?.children[THREADS]?.querySelector<HTMLElement>("a, button")?.focus();
  }, [all, justNow]);
  if (threads.length === 0) return null;
  return (
    <section className="home-threads" aria-labelledby="home-threads">
      <h2 id="home-threads">Pick up where you left off</h2>
      <ul ref={list}>
        {(all ? threads : threads.slice(0, THREADS)).map((thread, at) => (
          <Conversation key={`${thread.at} ${at}`} thread={thread} id={`home-thread-${at}`} />
        ))}
      </ul>
      {!all && threads.length > THREADS && (
        <p className="home-earlier">
          <button type="button" className="home-more" onClick={show}>Earlier conversations</button>
        </p>
      )}
    </section>
  );
}

export function HomeStart({ data, shared, empty, onFile, selectedFile }: {
  data: HomeData;
  /** What others shared with the person. */
  shared: ReactNode;
  /** What to say where there is nothing at all. */
  empty: ReactNode;
  onFile: (file: HomeFile, trigger: HTMLButtonElement) => void;
  selectedFile?: HomeFile;
}) {
  const { counts } = data;
  return (
    <FileAction.Provider value={{ open: onFile, selected: selectedFile }}><div className="home home-start">
      <News news={data.news} />
      <Often things={data.often} />
      <Threads threads={data.threads} />
      {shared}
      {counts.total === 0 ? <div className="items-empty">{empty}</div> : (
        <div className="home-foot">
          <p>
            {counts.new > 0 && (
              <span><Link to="/?list=new">{counts.new} new {counts.new === 1 ? "thing" : "things"}</Link> this week.</span>
            )}
            {counts.unused > 0 && (
              <span>
                <Link to="/?list=unused">{counts.unused} {counts.unused === 1 ? "engram" : "engrams"}</Link> not opened for a month.
              </span>
            )}
          </p>
          <Link to="/?list=all">See everything</Link>
        </div>
      )}
    </div></FileAction.Provider>
  );
}
