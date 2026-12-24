"use client";

import { useEffect, useRef, useState } from "react";
import { day, statusText, title, type Chat, type Order, type Usage } from "./api";
import { Product } from "./Product";

const orderStatus = (o: Order) =>
  o.status === "delivered" && o.delivered_on ? `Delivered ${day(o.delivered_on)}`
    : { processing: "Getting ready", shipped: "On its way", cancelled: "Cancelled", delivered: "Delivered" }[o.status];

const examples: Record<number, string[]> = {
  1: ["My lamp from order 1001 arrived broken", "Refund the wall clock in order 1003"],
  2: ["Please cancel order 1004", "I don't like the photo frame from order 1005, refund it"],
  3: ["Return the bookshelf from order 1006", "Show me order 1001"],
};

export function Customer({ customer, orders, chat, sending, error, usage, onSend, onRestart }: {
  customer: { id: number; name: string } | undefined;
  orders: Order[];
  chat: Chat | null;
  sending: string;
  error: string;
  usage: Usage | null;
  onSend: (text: string) => Promise<boolean>;
  onRestart: () => void;
}) {
  const [text, setText] = useState("");
  const scroller = useRef<HTMLDivElement>(null);
  const capped = usage?.left != null && chat?.status !== "with_staff"; // talking to staff has no daily cap
  const usedUp = capped && usage.left === 0;
  const count = chat?.events.length ?? 0;
  const decided = chat?.requests.filter((r) => r.status !== "pending").length ?? 0;

  useEffect(() => {
    const el = scroller.current;
    if (el && (count || sending)) el.scrollTop = el.scrollHeight;
  }, [count, sending, decided]);

  async function submit(message: string) {
    setText("");
    if (!(await onSend(message))) setText(message);
  }

  return (
    <>
      <div className="panel-head">
        <div>
          <h2>Customer chat</h2>
          <p className="muted">What {customer?.name.split(" ")[0] ?? "the customer"} sees</p>
        </div>
        {chat && <button className="quiet" disabled={!!sending} onClick={onRestart}>New chat</button>}
      </div>

      <div className="scroll" ref={scroller}>
        <h3>Your orders</h3>
        <ul className="orders">
          {orders.map((o) => (
            <li key={o.id}>
              <button disabled={!!sending || usedUp} aria-label={`Ask about order ${o.id}: ${o.items.map((i) => i.name).join(", ")}`} onClick={() => submit(`Where is order ${o.id}?`)}>
                <span className="products">{o.items.map((i) => <Product key={i.name} name={i.name} />)}</span>
                <strong>{o.items[0].name}{o.items.length > 1 && ` + ${o.items.length - 1} more`}</strong>
                <span className="muted">Order {o.id}</span>
                <span className="muted">{orderStatus(o)}</span>
              </button>
            </li>
          ))}
        </ul>

        <div role="log" aria-label="Conversation" className="messages">
          <div className="message agent"><p>Hi{customer && ` ${customer.name.split(" ")[0]}`}! How can I help with your order?</p></div>
          {!chat && !sending && customer && (
            <div className="examples">
              {[...examples[customer.id] ?? [], "I want to talk to a person"].map((e) => <button key={e} disabled={usedUp} onClick={() => submit(e)}>{e}</button>)}
            </div>
          )}
          {chat?.events.map((e) => (
            <div key={e.id} className={`message ${e.kind}`}>
              {e.kind === "staff" && <small>Staff</small>}
              <p>{e.text}</p>
            </div>
          ))}
          {sending && <div className="message customer"><p>{sending}</p></div>}
          {sending && chat?.status !== "with_staff" && <div className="message agent typing" aria-label="The agent is working"><i /><i /><i /></div>}
          {chat?.requests.map((r) => (
            <div key={r.id} className="receipt">
              <span>{title(r)}</span>
              <span className={`status ${r.status}`}>{statusText[r.status]}</span>
            </div>
          ))}
        </div>
      </div>

      {error && <p className="error pad" role="alert">{error}</p>}
      {capped && !error && (
        <p className="muted pad left" role={usedUp ? "alert" : undefined}>
          {usedUp ? usage.why : `${usage.left} message${usage.left === 1 ? "" : "s"} left today`}
        </p>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (text.trim() && !sending && !usedUp) submit(text.trim());
        }}
      >
        <input aria-label="Message as the customer" placeholder="Write a message" maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} />
        <button className="primary" disabled={!customer || !!sending || usedUp || !text.trim()}>Send</button>
      </form>
    </>
  );
}
