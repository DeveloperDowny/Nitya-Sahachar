import { useCallback, useEffect, useState } from "react";
import { Loading } from "../App.jsx";
import { api } from "../api.js";
import LiveCall from "./LiveCall.jsx";
import { CountUp, JourneyRing } from "./Motion.jsx";
import Worklist from "./Worklist.jsx";

const SIGN_LABEL = { urgent: "Act soon", watch: "Keep an eye on", good: "Going well" };

// Admin (the programme's care coordinator): today's worklist first, then the whole cohort with this week's numbers
// and the most important sign for each. A family member with several people sees just their list.
export default function Overview({ onOpen, isAdmin = true, onAdd, org }) {
  const [elders, setElders] = useState(null);
  const [notice, setNotice] = useState(null);
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0); // tells the worklist to reload with the list

  const load = useCallback(() => {
    api.elders().then(setElders).catch((err) => setNotice({ ok: false, text: err.message }));
    setRefresh((n) => n + 1);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function run(action, doneText) {
    setBusy(true);
    setNotice(null);
    try {
      const result = await action();
      const detail = Array.isArray(result) ? result.map((r) => `${r.elder}: ${r.result}`).join("; ") : "";
      setNotice({ ok: true, text: detail || doneText });
    } catch (err) {
      setNotice({ ok: false, text: err.message });
    }
    setBusy(false);
    load();
  }

  if (!elders) return <Loading text="Loading people…" />;

  return (
    <main className="overview">
      <div className="overview-head">
        <div>
          <h2>{isAdmin ? "Today" : "The people you help"}</h2>
          <p className="muted">
            {isAdmin
              ? `Sahachar calls every elder${org ? ` in ${org}` : ""} each morning. Work the list below; the AI makes the calls, people make the decisions.`
              : "Open someone to see how they are doing."}
          </p>
        </div>
        {isAdmin ? (
          <div className="overview-actions">
            <button className="button" onClick={onAdd}>Add someone</button>
            <button className="button button-primary" disabled={busy} onClick={() => run(api.runMorningCalls, "Morning calls done")}>
              {busy ? "Calling…" : "Run this morning's calls"}
            </button>
          </div>
        ) : (
          <button className="button button-primary" onClick={onAdd}>Add someone</button>
        )}
      </div>
      {notice && <p className={notice.ok ? "notice" : "notice notice-error"}>{notice.text}</p>}

      <LiveCall onUpdate={load} />

      {isAdmin && <Worklist onOpen={onOpen} refresh={refresh} />}

      {isAdmin && (
        <div className="cohort-head">
          <h2>Cohort</h2>
          <p className="muted">
            {elders.length} elders, from the newest to the longest with us, and how their last week went.
          </p>
        </div>
      )}

      <ul className="people">
        {elders.map((e, i) => (
          <li key={e.id} className="person" style={{ "--i": i }}>
            <button className="person-main" onClick={() => onOpen(e.id)}>
              <JourneyRing day={e.day} />
              <span className="person-day">
                Day {e.day} <span className="person-stage">{e.stage.name}</span>
              </span>
              <strong>{e.full_name}</strong>
              <span className="muted">
                {[e.age, e.city].filter(Boolean).join(", ")}{e.age || e.city ? ". " : ""}Family: {e.contacts.family.name} ({e.contacts.family.relation})
              </span>
              <span className="person-stats">
                <Stat label="Answered" value={e.latest_week.answered_pct} suffix="%" />
                <Stat label="Medicine taken" value={e.latest_week.medicine_pct} suffix="%" />
                <Stat label="Mood" value={e.latest_week.mood_avg} suffix="/5" />
              </span>
              {e.top_sign && (
                <span className={`sign-inline sign-${e.top_sign.level}`}>
                  <i aria-hidden="true" />
                  {SIGN_LABEL[e.top_sign.level]}: {e.top_sign.title}
                </span>
              )}
            </button>
            {isAdmin && <div className="person-actions">
              <button className="button" disabled={busy} onClick={() => run(() => api.callElder(e.id), `Called ${e.name}`)}>
                {e.phone_mode === "real" ? "Call phone now" : "Call now"}
              </button>
              <button className="button button-quiet" disabled={busy} onClick={() => run(() => api.noAnswer(e.id), `Recorded a missed call for ${e.name}`)}>
                Simulate no answer
              </button>
            </div>}
          </li>
        ))}
      </ul>
    </main>
  );
}

function Stat({ label, value, suffix }) {
  return (
    <span className="stat">
      <b>{value === null || value === undefined ? "–" : <CountUp value={value} suffix={suffix} decimals={Number.isInteger(value) ? 0 : 1} />}</b> {label}
    </span>
  );
}
