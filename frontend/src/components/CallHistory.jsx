import { useState } from "react";
import { api } from "../api.js";

const MOOD = ["", "Very low", "Low", "Okay", "Good", "Very good"];
const OUTCOME = {
  completed: "Completed",
  no_answer: "No answer",
  emergency_112: "Connected to 112",
  elderline: "Connected to Elderline",
  went_quiet: "Went quiet",
  hung_up: "Hung up",
  consent_declined: "Declined calls",
  in_progress: "In progress",
};

// The recent calls. Open one to read what was said.
export default function CallHistory({ elderId, calls }) {
  const [open, setOpen] = useState(null); // { id, transcript }

  async function toggle(call) {
    if (open?.id === call.id) return setOpen(null);
    const full = await api.call(elderId, call.id).catch(() => null);
    setOpen({ id: call.id, transcript: full?.transcript || [] });
  }

  return (
    <section className="calls" aria-label="Recent calls">
      <h3 className="section-title">Recent calls</h3>
      {calls.length === 0 && <p className="muted">No calls yet. The first morning call will appear here.</p>}
      <ol>
        {calls.map((call) => (
          <li key={call.id} className={call.answered ? "call" : "call is-missed"}>
            <button className="call-row" onClick={() => toggle(call)} aria-expanded={open?.id === call.id} disabled={!call.answered}>
              <span className="call-day">Day {call.day}</span>
              <span className="call-outcome">{OUTCOME[call.outcome] || call.outcome}</span>
              <span className="call-facts">
                {call.medicine && <span>Medicine {call.medicine === "taken" ? "taken" : call.medicine}</span>}
                {call.mood && <span>{MOOD[call.mood]} mood</span>}
                {call.signs?.length > 0 && <span className="call-sign">{call.signs.join(", ")}</span>}
                {call.keypad_used && <span>Used keypad</span>}
              </span>
            </button>
            {open?.id === call.id && (
              <div className="transcript">
                {open.transcript.map((line, i) =>
                  line.who === "system" ? (
                    <p key={i} className="event">{line.text}</p>
                  ) : (
                    <p key={i} className={line.who === "ai" ? "say say-ai" : "say say-elder"}>
                      {line.text}
                    </p>
                  ),
                )}
              </div>
            )}
          </li>
        ))}
      </ol>
    </section>
  );
}
