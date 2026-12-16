"use client";
import { useEffect, useState } from "react";

type Ev = { step: string; name?: string; intent?: string; reply?: string; status?: string; thread_id?: string };
type Turn = { q: string; steps: string[]; reply: string; customer: string; waiting?: string };
type Approval = { id: number; order_id: string; amount: number; reason: string };

export default function Page() {
  const [customer, setCustomer] = useState("C1");
  const [text, setText] = useState("Refund ORD-1002");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [key, setKey] = useState("");
  const [queue, setQueue] = useState<Approval[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function send(e: React.FormEvent) {
    e.preventDefault();
    if (!text.trim() || busy) return;
    const turn: Turn = { q: text, steps: [], reply: "", customer };
    const i = turns.length;
    const show = () => setTurns((t) => Object.assign([...t], { [i]: { ...turn } }));
    setBusy(true); setText(""); setError(""); show();
    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Customer-Id": customer },
        body: JSON.stringify({ message: turn.q }),
      });
      if (!res.ok || !res.body) throw new Error(`Chat failed (${res.status})`);
      const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
      let buf = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        const parts = (buf + value).split("\n\n");
        buf = parts.pop()!;
        for (const p of parts) {
          const ev: Ev = JSON.parse(p.slice(6));
          if (ev.step === "final") {
            turn.reply = ev.reply!;
            if (ev.status === "awaiting_approval") turn.waiting = ev.thread_id;
          } else turn.steps = [...turn.steps, ev.name ? `tool: ${ev.name}` : ev.step];
          show();
        }
      }
    } catch (err) { setError(String(err)); }
    setBusy(false);
  }

  async function load() {
    if (!key) return setQueue([]);
    const res = await fetch("/api/admin/approvals", { headers: { "X-Admin-Key": key } });
    setQueue(res.ok ? await res.json() : []);
  }

  async function decide(id: number, approved: boolean) {
    const res = await fetch(`/api/admin/approvals/${id}/decision`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Admin-Key": key },
      body: JSON.stringify({ approved }),
    });
    setError(res.ok ? "" : `Decision failed (${res.status})`);
    load();
  }

  // Poll the queue, and any paused chats so the customer sees the final answer.
  useEffect(() => {
    const timer = setInterval(async () => {
      load().catch(() => {});
      for (const t of turns.filter((t) => t.waiting)) {
        const res = await fetch(`/api/threads/${t.waiting}`, { headers: { "X-Customer-Id": t.customer } });
        if (!res.ok) continue;
        const s = await res.json();
        if (s.status === "done")
          setTurns((all) => all.map((x) => (x.waiting === t.waiting ? { ...x, reply: s.reply, waiting: undefined } : x)));
      }
    }, 2000);
    return () => clearInterval(timer);
  });

  return (
    <main>
      <section>
        <h2>Customer chat</h2>
        <select value={customer} onChange={(e) => { setCustomer(e.target.value); setTurns([]); }} disabled={busy}>
          {["C1", "C2", "C3", "C4"].map((c) => <option key={c}>{c}</option>)}
        </select>
        {turns.map((t, i) => (
          <div className="card" key={i}>
            <b>{t.q}</b>
            <div className="steps">{t.steps.join(" → ")}</div>
            <div>{t.reply || "…"}</div>
          </div>
        ))}
        <form className="row" onSubmit={send}>
          <input value={text} onChange={(e) => setText(e.target.value)} aria-label="Message" />
          <button disabled={busy}>Send</button>
        </form>
        {error && <div role="alert">{error}</div>}
      </section>
      <section>
        <h2>Approval queue</h2>
        <input type="password" placeholder="Admin API key" value={key} onChange={(e) => setKey(e.target.value)} />
        {queue.length === 0 && <div>No pending approvals.</div>}
        {queue.map((a) => (
          <div className="card" key={a.id}>
            <b>{a.order_id} · ₹{a.amount.toLocaleString("en-IN")}</b>
            <div>{a.reason}</div>
            <div className="row">
              <button onClick={() => decide(a.id, true)}>Approve</button>
              <button onClick={() => decide(a.id, false)}>Reject</button>
            </div>
          </div>
        ))}
      </section>
    </main>
  );
}
