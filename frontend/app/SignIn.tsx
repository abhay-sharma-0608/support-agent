"use client";

import { useState } from "react";
import { call } from "./api";

export function SignIn({ demo, onSignedIn }: { demo: boolean; onSignedIn: () => void }) {
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function signIn(path: string, body: unknown) {
    setBusy(true);
    setError("");
    try {
      await call(path, body);
      return onSignedIn();
    } catch (e) {
      setError((e as Error).message);
      setPassword("");
    }
    setBusy(false);
  }

  return (
    <>
      <div className="panel-head">
        <div>
          <h2>Staff desk</h2>
          <p className="muted">For staff only</p>
        </div>
      </div>
      <form
        className="sign-in"
        onSubmit={(e) => {
          e.preventDefault();
          signIn("/api/sign-in", { password });
        }}
      >
        <h3>Sign in to see what the agent does and approve requests</h3>
        {demo && (
          <>
            <button type="button" className="primary" disabled={busy} onClick={() => signIn("/api/demo-sign-in", {})}>Use the demo login</button>
            <p className="muted">No password needed. You&apos;ll only see chats started in this browser.</p>
            <hr />
          </>
        )}
        <label htmlFor="password">Staff password</label>
        <input id="password" type="password" autoComplete="current-password" maxLength={200} value={password} onChange={(e) => setPassword(e.target.value)} />
        {error && <p className="error" role="alert">{error}</p>}
        <button className={demo ? undefined : "primary"} disabled={busy || !password}>Sign in</button>
      </form>
    </>
  );
}
