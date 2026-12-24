"use client";

import { useCallback, useEffect, useState } from "react";
import { ApiError, call, type Chat, type Order, type Usage } from "./api";
import { Customer } from "./Customer";
import { Desk, type Home } from "./Desk";
import { SignIn } from "./SignIn";

type Config = { customers: { id: number; name: string }[]; ai: string | null; demo_login: boolean };

/** What the staff desk shows, or null if nobody is signed in. */
async function loadDesk(viewing: string | null) {
  try {
    const [home, chat] = await Promise.all([call<Home>("/api/staff"), viewing ? call<Chat>(`/api/staff/chats/${viewing}`) : null]);
    return { home, chat };
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) return null;
    throw e;
  }
}

export default function Page() {
  const [config, setConfig] = useState<Config | null>(null);
  const [customer, setCustomer] = useState(1);
  const [orders, setOrders] = useState<Order[]>([]);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [chat, setChat] = useState<Chat | null>(null);
  const [sending, setSending] = useState("");
  const [signedIn, setSignedIn] = useState(true); // until the server says otherwise
  const [home, setHome] = useState<Home | null>(null);
  const [viewing, setViewing] = useState<string | null>(null);
  const [viewed, setViewed] = useState<Chat | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [deskError, setDeskError] = useState("");
  const [side, setSide] = useState<"customer" | "staff">("customer");
  const chatId = chat?.id ?? null;

  useEffect(() => {
    call<Config>("/api/config").then(setConfig).catch((e) => setError(e.message));
  }, []);

  const load = useCallback(() => Promise.all([
    signedIn ? loadDesk(viewing) : null,
    chatId && !sending ? call<Chat>(`/api/chats/${chatId}`) : null,
    call<Order[]>(`/api/customers/${customer}/orders`),
    call<Usage>("/api/usage"),
  ]), [signedIn, viewing, chatId, sending, customer]);
  const show = useCallback(([desk, c, o, u]: Awaited<ReturnType<typeof load>>) => {
    setSignedIn(!!desk);
    setHome(desk?.home ?? null);
    setViewed(desk?.chat ?? null);
    if (c) setChat(c);
    setOrders(o);
    setUsage(u);
  }, []);

  // Refresh quickly while the agent works, so its steps appear one by one.
  useEffect(() => {
    let current = true;
    const refresh = () => !document.hidden && load().then((data) => current && show(data)).catch(() => {});
    refresh();
    const timer = setInterval(refresh, sending ? 700 : 3000);
    return () => {
      current = false;
      clearInterval(timer);
    };
  }, [load, show, sending]);

  async function send(text: string) {
    setSending(text);
    setError("");
    try {
      const open = chat ?? (await call<Chat>("/api/chats", { customer_id: customer }));
      setChat(open);
      setViewing(open.id);
      setChat(await call<Chat>(`/api/chats/${open.id}/messages`, { text }));
      return true;
    } catch (e) {
      setError((e as Error).message);
      return false;
    } finally {
      setSending("");
    }
  }

  async function act(path: string, body: unknown) {
    setBusy(true);
    setDeskError("");
    let ok = true;
    try {
      await call(path, body);
    } catch (e) {
      setDeskError((e as Error).message);
      ok = false;
    }
    await load().then(show).catch(() => {});
    setBusy(false);
    return ok;
  }

  function restart(id: number) {
    if (id !== customer) setOrders([]);
    setCustomer(id);
    setChat(null);
    setViewing(null);
    setViewed(null);
    setError("");
  }

  const waiting = home?.requests.filter((r) => r.status === "pending").length ?? 0;

  return (
    <div className="app">
      <header>
        <div>
          <h1>Demo Home Store</h1>
          <p className="muted">
            {!config ? "A made-up shop" : !config.ai
              ? "Practice mode: fixed replies, no AI"
              : `Replies by AI (${config.ai}). Don't type anything private`}
          </p>
        </div>
        <fieldset disabled={!!sending}>
          <legend>Chat as</legend>
          {config?.customers.map((c) => (
            <label key={c.id}>
              <input type="radio" name="customer" checked={customer === c.id} onChange={() => restart(c.id)} />
              <span>{c.name}</span>
            </label>
          ))}
        </fieldset>
      </header>

      <div className="switch" role="group" aria-label="Side to show">
        <button aria-pressed={side === "customer"} onClick={() => setSide("customer")}>Customer</button>
        <button aria-pressed={side === "staff"} onClick={() => setSide("staff")}>Staff desk{waiting > 0 && ` (${waiting})`}</button>
      </div>

      <main data-side={side}>
        <section className="panel customer-side" aria-label="Customer chat">
          <Customer
            key={customer}
            customer={config?.customers.find((c) => c.id === customer)}
            orders={orders}
            chat={chat}
            sending={sending}
            error={error}
            usage={usage}
            onSend={send}
            onRestart={() => restart(customer)}
          />
        </section>
        <section className="panel staff-side" aria-label="Staff desk">
          {!signedIn ? <SignIn demo={!!config?.demo_login} onSignedIn={() => setSignedIn(true)} /> : <Desk
            home={home}
            chat={viewed}
            currentId={chatId}
            viewing={viewing}
            working={!!sending && viewing === chatId}
            busy={busy}
            error={deskError}
            onView={(id) => { setViewed(null); setViewing(id); }}
            onDecide={(id, decision) => act(`/api/staff/requests/${id}`, { decision })}
            onReply={(text) => act(`/api/staff/chats/${viewing}/reply`, { text })}
            onSignOut={async () => {
              if (await act("/api/sign-out", {})) setSignedIn(false);
            }}
          />}
        </section>
      </main>
    </div>
  );
}
