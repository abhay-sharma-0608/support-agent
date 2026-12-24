"use client";

import { useEffect, useRef, useState } from "react";
import { day, rupees, title, type Chat, type Event, type Request } from "./api";

export type Home = { demo: boolean; requests: Request[]; chats: { id: string; status: Chat["status"]; customer: string; first: string }[] };

const reasons: Record<string, string> = { changed_mind: "Changed their mind", damaged: "Arrived damaged", wrong_item: "Got the wrong item", cancel: "Asked to cancel" };
/* eslint-disable @typescript-eslint/no-explicit-any -- tool results have a different shape per tool */
const explain: Record<string, (given: any, result: any) => [string, string]> = {
  list_orders: (_, r) => ["Listed the customer's orders", `${r.orders?.length} found`],
  get_order: (g, r) => [`Looked up order ${g?.order_id}`, r.delivered_on ? `Delivered ${day(r.delivered_on)}` : `Status: ${r.status}`],
  search_policy: (_, r) => ["Searched the shop's policies", r.sections?.length ? `Best match: ${r.sections[0].title.split(": ")[1]}` : "Nothing found"],
  request_refund: (_, r) => ["Checked the refund rules", `Allowed. ${rupees(r.amount ?? 0)} needs your approval`],
  request_cancellation: (g) => [`Checked if order ${g?.order_id} can be cancelled`, "Allowed. It needs your approval"],
  hand_to_person: () => ["Passed the chat to staff", "The agent has stopped replying"],
};

function Step({ event }: { event: Event }) {
  const refused = event.result?.error as string | undefined;
  const [what, outcome] = explain[event.name ?? ""]?.(event.arguments, event.result ?? {}) ?? [`Tried an unknown tool: ${event.name}`, ""];
  return (
    <li className={refused ? "step refused" : "step"}>
      <details>
        <summary>
          <strong>{what}</strong>
          <span>{refused ? `Stopped: ${refused}` : outcome}</span>
        </summary>
        <pre>{JSON.stringify({ given: event.arguments, result: event.result }, null, 2)}</pre>
      </details>
    </li>
  );
}

export function Desk({ home, chat, currentId, viewing, working, busy, error, onView, onDecide, onReply, onSignOut }: {
  home: Home | null;
  chat: Chat | null;
  currentId: string | null;
  viewing: string | null;
  working: boolean;
  busy: boolean;
  error: string;
  onView: (id: string) => void;
  onDecide: (id: number, decision: "approved" | "declined") => void;
  onReply: (text: string) => Promise<boolean>;
  onSignOut: () => void;
}) {
  const [reply, setReply] = useState("");
  const waiting = home?.requests.filter((r) => r.status === "pending") ?? [];
  const scroller = useRef<HTMLDivElement>(null);
  const count = chat?.events.length ?? 0;

  useEffect(() => {
    const el = scroller.current;
    if (el && count) el.scrollTop = el.scrollHeight; // keep the newest step in view
  }, [count, working, waiting.length]);

  return (
    <>
      <div className="panel-head">
        <div>
          <h2>Staff desk</h2>
          <p className="muted">{home?.demo ? "Demo: your own chats only" : "The agent, step by step"}</p>
        </div>
        <div className="head-tools">
        {!!home?.chats.length && (
          <select aria-label="Chat to look at" value={viewing ?? ""} onChange={(e) => onView(e.target.value)}>
            {!home.chats.some((c) => c.id === viewing) && <option value={viewing ?? ""}>Choose a chat</option>}
            {home.chats.map((c) => (
              <option key={c.id} value={c.id}>{c.id === currentId ? "This chat" : `${c.customer}: ${c.first.slice(0, 30)}`}{c.status === "with_staff" ? " (needs a person)" : ""}</option>
            ))}
          </select>
        )}
          <button className="quiet" disabled={busy} onClick={onSignOut}>Sign out</button>
        </div>
      </div>

      {waiting.length > 0 && <div className="approvals">
        {waiting.map((r) => (
          <article key={r.id} className="approval">
            <h3>Needs your approval</h3>
            <p className="amount">{title(r)}</p>
            <p>{r.customer}, order {r.order_id}. Agent&apos;s reason: {reasons[r.reason] ?? r.reason}.</p>
            <p className="muted">Customer wrote: “{r.details}”</p>
            <div className="actions">
              <button className="primary" disabled={busy} aria-label={`Approve: ${title(r)}`} onClick={() => onDecide(r.id, "approved")}>Approve</button>
              <button disabled={busy} aria-label={`Decline: ${title(r)}`} onClick={() => onDecide(r.id, "declined")}>Decline</button>
              {r.chat_id !== viewing && <button className="quiet" onClick={() => onView(r.chat_id)}>See chat</button>}
            </div>
          </article>
        ))}
      </div>}

      <div className="scroll" ref={scroller}>
        {!chat && (
          <div className="empty">
            <p><strong>Send a message as the customer.</strong></p>
            <p className="muted">Each step the agent takes will show up here. Refunds and cancellations wait for your approval.</p>
          </div>
        )}
        {chat && (
          <ol className="trail" aria-label="What happened in this chat">
            {chat.events.map((e) =>
              e.kind === "tool" ? <Step key={e.id} event={e} /> : (
                <li key={e.id} className={`said ${e.kind}`}>
                  <small>{{ customer: chat.customer, agent: "Agent", staff: "Staff" }[e.kind]}</small>
                  <p>{e.text}</p>
                  {e.problem && <p className="error">{e.problem}</p>}
                </li>
              ),
            )}
            {working && <li className="said muted">Agent is working…</li>}
          </ol>
        )}
      </div>

      {error && <p className="error pad" role="alert">{error}</p>}
      {chat && (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (reply.trim() && (await onReply(reply.trim()))) setReply("");
          }}
        >
          <input aria-label="Reply as staff" placeholder="Reply as staff and take over" maxLength={1000} value={reply} onChange={(e) => setReply(e.target.value)} />
          <button disabled={busy || !reply.trim()}>Reply</button>
        </form>
      )}
    </>
  );
}
