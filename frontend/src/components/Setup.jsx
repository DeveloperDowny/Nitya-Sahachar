import { useEffect, useState } from "react";
import { Loading } from "../App.jsx";
import { api } from "../api.js";
import LiveCall from "./LiveCall.jsx";

// Admin: which services are connected, what each one gives the elder, and exactly what to set if it is missing.
// Values are never shown, only whether they are set.
export default function Setup() {
  const [status, setStatus] = useState(null);

  useEffect(() => {
    api.status().then(setStatus).catch(() => setStatus({}));
  }, []);

  if (!status) return <Loading text="Checking services…" />;
  const parts = status.twilio_parts || {};

  return (
    <main className="setup">
      <div className="setup-intro">
        <h2>Setup</h2>
        <p>
          Sahachar runs without any keys: calls are simulated and answers are understood with built-in rules. Each key below
          makes it more real. Put them in a <code>.env</code> file next to <code>docker-compose.yml</code>, then restart.
        </p>
      </div>

      <ul className="services">
        <Service on={status.database} name="Database" provider="MongoDB"
          gives="Calls, history and messages are saved and survive restarts."
          without="The database can't be reached. Check that the mongo service is running, or the MONGODB_URI value."
          keys={["MONGODB_URI"]} keysOptional />
        <Service on={status.sarvam} name="Voice in Hindi and Marathi" provider="Sarvam AI"
          gives="Sahachar listens to the elder and speaks in a natural Indian voice on real calls."
          without="Real calls can't listen or speak until this is set. Simulated calls still work."
          keys={["SARVAM_API_KEY"]} />
        <Service on={status.gemini} name="Understanding free speech" provider={`Google Gemini${status.gemini_model ? ` (${status.gemini_model})` : ""}`}
          gives="Understands answers in the elder's own words and chats about the news. Warning words are still checked in code."
          without="Built-in rules understand yes/no answers, orders and warning words."
          keys={["GEMINI_API_KEY", "GEMINI_MODEL"]} />
        <Service on={status.phone_calls_ready} name="Real phone calls" provider="Twilio"
          gives="“Call phone now” rings the demo elder's real phone, and the call appears live here."
          without={`“Call phone now” rings Kaushalya's phone screen in the app instead: open ${window.location.origin}/#phone/kaushalya on a phone. Turn on real calls with PHONE_LINE=twilio (needs a paid Twilio account).`}
          keys={[...Object.keys(parts), "PHONE_LINE"]} parts={{ ...parts, PHONE_LINE: status.phone_line === "twilio" }} />
      </ul>

      <h3 className="section-title">Running the morning calls</h3>
      <p className="setup-note setup-gap">
        Press “Run this morning's calls” on the People page, or call the API: open <a href="/docs">/docs</a>, run{" "}
        <code>POST /api/login</code> as the admin, then <code>POST /api/admin/morning-calls</code>. One elder at a time:{" "}
        <code>POST /api/admin/elders/{"{id}"}/call</code>.
      </p>

      <h3 className="section-title">Call in progress</h3>
      <LiveCall showIdle />

      <p className="setup-note">
        For real calls, <code>PUBLIC_BASE_URL</code> must be this server's public https address (for example the Cloud Run
        URL) so Twilio can reach it. A Twilio trial account can't run Sahachar's call (it blocks recording and custom call
        flows), so real calls need a paid account with calls to India turned on in Geo permissions.
      </p>
    </main>
  );
}

function Service({ on, name, provider, gives, without, keys, parts, keysOptional }) {
  return (
    <li className={on ? "service is-on" : "service"}>
      <div className="service-state">
        <i aria-hidden="true" />
        {on ? "Connected" : "Not set"}
      </div>
      <div className="service-main">
        <h3>{name}</h3>
        <p className="service-provider">{provider}</p>
        <p>{on ? gives : without}</p>
      </div>
      <ul className="service-keys">
        {keys.map((key) => {
          const set = parts ? parts[key] : on;
          return (
            <li key={key} className={set ? "key-set" : ""}>
              <code>{key}</code> {set ? "set" : keysOptional ? "default" : "missing"}
            </li>
          );
        })}
      </ul>
    </li>
  );
}
