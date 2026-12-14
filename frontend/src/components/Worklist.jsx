import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";

const LEVEL = { urgent: "Act soon", watch: "Keep an eye on" };
const time = (iso) => new Date(iso).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });

// The care coordinator's worklist: of everyone Sahachar called, who needs a person today.
// Act soon first, then Keep an eye on. "Mark as followed up" clears someone for the day; anything new brings them back.
// `refresh` changes whenever the page reloads its data (after the morning calls, a call ending...).
export default function Worklist({ onOpen, refresh }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [noting, setNoting] = useState(null); // the elder whose follow-up note is being written
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    api.worklist().then((w) => {
      setData(w);
      setError(null);
    }).catch((err) => setError(err.message));
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(load, 8000); // alerts raised on calls appear without a refresh
    return () => clearInterval(timer);
  }, [load, refresh]);

  async function save(elderId) {
    setBusy(true);
    try {
      await api.followUp(elderId, note);
      setNoting(null);
      setNote("");
      load();
    } catch (err) {
      setError(err.message);
    }
    setBusy(false);
  }

  if (error && !data) return <p className="notice notice-error">{error}</p>;
  if (!data) return null;
  const { open, done, counts } = data;

  return (
    <section className="worklist" aria-label="Today's worklist">
      <div className="worklist-head">
        <h2>Today's worklist</h2>
        <p className="muted">
          {counts.called} of {counts.elders} elders called today, {counts.answered} answered.{" "}
          {open.length
            ? `${counts.act_soon} to act on soon, ${counts.keep_an_eye} to keep an eye on.`
            : "Nobody needs a person right now."}
        </p>
      </div>
      {error && <p className="notice notice-error">{error}</p>}

      {open.length > 0 && (
        <ol className="work-items">
          {open.map((item, i) => (
            <li key={item.elder_id} className={`work-item sign-${item.level}`} style={{ "--i": i }}>
              <div className="work-main">
                <span className="sign-level">
                  <i aria-hidden="true" />
                  {LEVEL[item.level]}
                </span>
                <button className="work-name" onClick={() => onOpen(item.elder_id)}>
                  {item.full_name}
                  {item.city && <span className="muted">, {item.city}</span>}
                </button>
                <ul className="work-reasons">
                  {item.reasons.map((r, j) => (
                    <li key={j}>
                      {r.title}
                      {r.detail && <span className="muted"> {r.detail}</span>}
                    </li>
                  ))}
                </ul>
                {item.followed_up && (
                  <p className="work-note muted">
                    Followed up earlier today by {item.followed_up.by} at {time(item.followed_up.at)}; something new came up since.
                  </p>
                )}
              </div>
              {noting === item.elder_id ? (
                <form className="work-actions work-form" onSubmit={(e) => { e.preventDefault(); save(item.elder_id); }}>
                  <input
                    autoFocus
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    maxLength={280}
                    placeholder="What was done? (optional) e.g. Called her son; doctor visit tomorrow"
                    aria-label={`Follow-up note for ${item.name}`}
                  />
                  <button className="button button-primary" disabled={busy}>{busy ? "Saving…" : "Save"}</button>
                  <button type="button" className="button button-quiet" onClick={() => { setNoting(null); setNote(""); }}>Cancel</button>
                </form>
              ) : (
                <div className="work-actions">
                  <button className="button" onClick={() => onOpen(item.elder_id)}>Open</button>
                  <button className="button button-primary" onClick={() => { setNoting(item.elder_id); setNote(""); }}>
                    Mark as followed up
                  </button>
                </div>
              )}
            </li>
          ))}
        </ol>
      )}

      {done.length > 0 && (
        <p className="worklist-done">
          <b>Followed up today:</b>{" "}
          {done.map((d, i) => (
            <span key={d.elder_id}>
              {i > 0 && ", "}
              <button className="link" onClick={() => onOpen(d.elder_id)}>{d.name}</button> ({d.followed_up.by}, {time(d.followed_up.at)}
              {d.followed_up.note ? `: ${d.followed_up.note}` : ""})
            </span>
          ))}
        </p>
      )}
    </section>
  );
}
