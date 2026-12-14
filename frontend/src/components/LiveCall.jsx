import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";

// The call happening right now, if any (a real phone call or a simulated one), updated every second.
// Pass elderId to show only that person's call. `onUpdate` runs when the call ends, to refresh the page.
export default function LiveCall({ elderId, onUpdate, showIdle = false }) {
  const [call, setCall] = useState(null);
  const wasLive = useRef(false);
  const boxRef = useRef(null);

  useEffect(() => {
    let stopped = false;
    async function poll() {
      const live = await api.live().catch(() => null);
      if (stopped) return;
      const mine = live && (!elderId || live.elder_id === elderId) ? live : null;
      if (wasLive.current && !mine) onUpdate?.();
      wasLive.current = Boolean(mine);
      setCall(mine);
    }
    poll();
    const timer = setInterval(poll, 1000);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, [elderId, onUpdate]);

  useEffect(() => {
    const box = boxRef.current;
    if (box) box.scrollTop = box.scrollHeight;
  }, [call?.transcript.length]);

  if (!call) {
    return showIdle ? <p className="muted live-idle">No call in progress.</p> : null;
  }

  return (
    <section className="live-call" aria-label="Call in progress">
      <div className="live-head">
        <span className="on-air">
          <i /> {{ phone: "On the phone now", browser: "On the phone screen now" }[call.channel] || "Simulated call now"}
        </span>
        <strong>{call.elder_name}</strong>
      </div>
      {call.banner && <p className={`banner banner-${call.banner.kind}`}>{call.banner.text}</p>}
      <div className="live-lines" ref={boxRef}>
        {call.transcript.map((line, i) =>
          line.who === "system" ? (
            <p key={i} className="event">{line.text}</p>
          ) : (
            <div key={i} className={line.who === "ai" ? "say say-ai" : "say say-elder"}>
              <p>{line.text}</p>
              {line.meta?.intent && (
                <small>
                  Understood as {line.meta.intent.replace("_", " ")}, {Math.round((line.meta.confidence ?? 0) * 100)}% sure
                </small>
              )}
            </div>
          ),
        )}
      </div>
    </section>
  );
}
