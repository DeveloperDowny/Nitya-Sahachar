import { api } from "../api.js";

// What the family receives on WhatsApp: daily summaries, urgent alerts, and orders waiting for approval.
// Newest messages sit at the bottom, like WhatsApp: the list is drawn newest-first in a reversed column,
// so the panel opens at the latest message without any scrolling code.
export default function FamilyFeed({ elder, messages, onChange }) {
  const family = elder.contacts.family.name;
  const newestFirst = [...messages].reverse();

  async function decide(orderId, approve) {
    await api.decide(orderId, approve).catch(() => {});
    onChange();
  }

  return (
    <section className="chat" aria-label={`${family}'s WhatsApp`}>
      <div className="chat-head">
        <strong>{family}'s WhatsApp</strong>
        <span>Messages from Sahachar about {elder.name}</span>
      </div>
      <div className="chat-body">
        {messages.length === 0 && <p className="chat-empty">Updates arrive here during and after each call.</p>}
        {newestFirst.map((msg) => (
          <article key={msg.id} className={`bubble bubble-${msg.level === "urgent" ? "urgent" : msg.kind}`}>
            <p>{msg.text}</p>
            {msg.kind === "approval" && !msg.decided && (
              <div className="bubble-choices">
                <button onClick={() => decide(msg.order_id, true)}>Approve</button>
                <button onClick={() => decide(msg.order_id, false)}>Decline</button>
              </div>
            )}
            {msg.decided && <p className="bubble-decided">{msg.decided === "approved" ? "Approved" : "Declined"}</p>}
            <time>{new Date(msg.created_at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</time>
          </article>
        ))}
      </div>
    </section>
  );
}
