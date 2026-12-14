import { useCallback, useEffect, useState } from "react";
import { Loading } from "../App.jsx";
import { api } from "../api.js";
import CallHistory from "./CallHistory.jsx";
import CarePanel from "./CarePanel.jsx";
import { BarChart, LineChart } from "./Charts.jsx";
import FamilyFeed from "./FamilyFeed.jsx";
import LiveCall from "./LiveCall.jsx";
import { CountUp, JourneyBar, Reveal } from "./Motion.jsx";

const LANGUAGE = { hi: "Hindi", mr: "Marathi" };
const pct = (v) => `${v}%`;

// One elder, as their family sees them: signs to watch, then and now, trends, calls and messages.
export default function ElderPage({ elderId, isAdmin, onBack }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [tab, setTab] = useState("overview");

  const load = useCallback(() => {
    api.elder(elderId).then(setData).catch((err) => setError(err.message));
  }, [elderId]);

  useEffect(() => {
    load();
    const timer = setInterval(load, 5000); // new calls and messages appear without a refresh
    return () => clearInterval(timer);
  }, [load]);

  if (error) return <p className="form-error">{error}</p>;
  if (!data) return <Loading text="Loading history…" />;

  const { elder, day, stage, compare, weekly, signs, calls, messages, gaps, helpers } = data;
  const care = <CarePanel elder={elder} gaps={gaps} helpers={helpers} onChange={load} />;
  const family = elder.contacts.family;
  const med = elder.medicine;
  const daysLeft = med ? Math.floor(med.tablets_left / Math.max(med.dose_per_day, 1)) : null;

  const urgent = signs.filter((x) => x.level === "urgent").length;
  const TABS = [
    { id: "overview", label: "Overview", badge: urgent || null, alert: urgent > 0 },
    { id: "trends", label: "Trends" },
    { id: "calls", label: "Calls", badge: calls.length || null },
    { id: "whatsapp", label: "WhatsApp" },
    { id: "care", label: "Care team", badge: gaps.length || null, alert: false },
  ];

  return (
    <main className="elder-page">
      {onBack && (
        <button className="link back" onClick={onBack}>
          Back to the list
        </button>
      )}

      <Reveal as="section" i={0} className="elder">
        <div className="elder-who">
          <span className="elder-day">Day {day} with Sahachar</span>
          <span className="elder-stage">{stage.name}</span>
          <h2>{elder.full_name}</h2>
          <p>
            {[elder.age, elder.city && `lives alone in ${elder.city}`].filter(Boolean).join(", ")}
            {elder.age || elder.city ? ". " : ""}Sahachar calls every morning in {LANGUAGE[elder.language]}.{" "}
            {helpers.length > 1 ? `${helpers.length} people help ${elder.name}.` : family.lives_in ? `${family.name} (${family.relation}) lives in ${family.lives_in}.` : ""}
          </p>
        </div>
        <dl className="elder-facts">
          <Fact label="Companion's name" value={elder.agent_name} />
          {med ? (
            <Fact label={`${med.name}${med.condition ? ` (${med.condition})` : ""}`} value={med.refill_pending ? "Refill on the way" : `${daysLeft} days left`} warn={daysLeft <= 4 && !med.refill_pending} />
          ) : (
            <Fact label="Daily medicine" value="Not added yet" />
          )}
          <Fact label="Remembers" value={elder.memory?.[elder.memory.length - 1]?.en || "nothing yet"} />
          <Fact label="Neighbour" value={elder.contacts.neighbour?.name || "Not added yet"} />
        </dl>
      </Reveal>

      {elder.onboarding && <PatientCard o={elder.onboarding} />}

      <Reveal i={1} className="stage-row">
        <p className="stage-note">{stage.text}</p>
        <JourneyBar day={day} />
      </Reveal>

      {isAdmin && <PhoneBar elderId={elderId} name={elder.name} />}
      <LiveCall elderId={elderId} onUpdate={load} />

      <Reveal i={2} as="nav" className="page-tabs" aria-label={`${elder.name}'s sections`}>
        {TABS.map((t) => (
          <button key={t.id} className={tab === t.id ? "page-tab is-on" : "page-tab"} onClick={() => setTab(t.id)} aria-current={tab === t.id}>
            {t.label}
            {t.badge && <span className={t.alert ? "tab-badge is-alert" : "tab-badge"}>{t.badge}</span>}
          </button>
        ))}
      </Reveal>

      <div className="tab-panel" key={tab}>
        {tab === "overview" && (
          <>
            {gaps.length > 0 && (
              <button className="nudge" onClick={() => setTab("care")}>
                <strong>{gaps.length} detail{gaps.length === 1 ? "" : "s"} still needed</strong>
                <span>{gaps[0].title}{gaps.length > 1 ? ` and ${gaps.length - 1} more` : ""}. Add them in Care team.</span>
              </button>
            )}
            <div className="two-col">
              <Signs signs={signs} hasCalls={calls.length > 0} />
              <Compare rows={compare} />
            </div>
          </>
        )}

        {tab === "trends" &&
          (weekly.length < 2 ? (
            <p className="muted empty-trends">
              {weekly.length === 0
                ? `No calls yet. Charts start after ${elder.name}'s first week of morning calls.`
                : `One week of calls so far. Charts start from the second week, so there is a change to show.`}
            </p>
          ) : (
            <div className="chart-grid">
              <LineChart title="Medicine taken" weeks={weekly} field="medicine_pct" max={100} ticks={[0, 50, 100]} format={pct} />
              <LineChart title="Calls answered" weeks={weekly} field="answered_pct" max={100} ticks={[0, 50, 100]} format={pct} />
              <LineChart title="Mood, out of 5" weeks={weekly} field="mood_avg" max={5} ticks={[1, 3, 5]} format={(v) => v} />
              <BarChart title="Warning signs mentioned" weeks={weekly} field="signs" format={(v) => `${v} mention${v === 1 ? "" : "s"}`} />
            </div>
          ))}

        {tab === "calls" && <CallHistory elderId={elderId} calls={calls} />}
        {tab === "whatsapp" && <FamilyFeed elder={elder} messages={messages} onChange={load} isAdmin={isAdmin} />}
        {tab === "care" && care}
      </div>
    </main>
  );
}

// Admin only: where this elder's phone screen is, and a button to ring it.
function PhoneBar({ elderId, name }) {
  const [note, setNote] = useState(null);
  async function ring() {
    try {
      await api.ring(elderId);
      setNote(`Ringing ${name}'s phone screen…`);
    } catch (err) {
      setNote(err.message);
    }
  }
  return (
    <section className="phone-bar" aria-label={`${name}'s phone screen`}>
      <button className="button" onClick={ring}>Ring {name}'s phone</button>
      {note && <small role="status">{note}</small>}
    </section>
  );
}

function Fact({ label, value, warn }) {
  return (
    <div className={warn ? "fact is-warn" : "fact"}>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}

const SIGN_LABEL = { urgent: "Act soon", watch: "Keep an eye on", good: "Going well" };

function Signs({ signs, hasCalls }) {
  return (
    <section className="signs" aria-label="Signs to watch">
      <h3 className="section-title">What to know this fortnight</h3>
      {signs.length === 0 && (
        <p className="muted">{hasCalls ? "Nothing unusual in the last two weeks." : "No calls yet. Signs to watch appear here after the first calls."}</p>
      )}
      <ul>
        {signs.map((s, i) => (
          <li key={s.title} className={`sign sign-${s.level}`} style={{ "--i": i }}>
            <span className="sign-level">
              <i aria-hidden="true" />
              {SIGN_LABEL[s.level]}
            </span>
            <strong>{s.title}</strong>
            <p>{s.detail}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Compare({ rows }) {
  const show = (v, suffix = "") =>
    v === null || v === undefined ? "–" : <CountUp value={v} suffix={suffix} decimals={Number.isInteger(v) ? 0 : 1} />;
  const lines = [
    ["Calls answered", (r) => show(r.answered_pct, "%")],
    ["Medicine taken", (r) => show(r.medicine_pct, "%")],
    ["Mood, out of 5", (r) => show(r.mood_avg)],
    ["Warning signs", (r) => show(r.signs)],
    ["Days felt lonely", (r) => show(r.lonely_days)],
  ];
  return (
    <section className="compare" aria-label="Then and now">
      <h3 className="section-title">Then and now</h3>
      <table>
        <thead>
          <tr>
            <th scope="col">
              <span className="visually-hidden">Measure</span>
            </th>
            {rows.map((r) => (
              <th key={r.label} scope="col">
                {r.label}
                <small>{r.range}</small>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {lines.map(([label, value]) => (
            <tr key={label}>
              <th scope="row">{label}</th>
              {rows.map((r) => (
                <td key={r.label}>{value(r)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}


// What a responder would need in an emergency, from the onboarding form.
function PatientCard({ o }) {
  const abha = o.abha_id && o.abha_id.length === 14 ? `${o.abha_id.slice(0, 2)}-${o.abha_id.slice(2, 6)}-${o.abha_id.slice(6, 10)}-${o.abha_id.slice(10)}` : o.abha_id;
  const phone = (p) => (p?.phone ? ` · ${p.phone}` : "");
  return (
    <section className="patient-card">
      <h3>Patient and emergency details</h3>
      <dl className="elder-facts">
        <Fact label="ABHA ID" value={abha || "-"} />
        <Fact label="Address" value={o.address || "-"} />
        {o.hospitalization_reason && <Fact label="Hospitalised for" value={o.hospitalization_reason} />}
        {o.discharge_reason && <Fact label="At discharge" value={`${o.discharge_reason}${o.discharge_date ? ` (${o.discharge_date})` : ""}`} />}
        <Fact label="Medicines" value={(o.medicines || []).map((m) => `${m.name} (${m.quantity})`).join(", ") || "-"} />
        <Fact label="Primary care person" value={`${o.care_person?.name || "-"}${phone(o.care_person)}`} />
        <Fact label="Neighbours" value={(o.neighbours || []).map((n) => `${n.name}${phone(n)}`).join(", ") || "-"} />
        {o.doctor && <Fact label="Primary doctor" value={`${o.doctor.name}${phone(o.doctor)}`} />}
        {(o.extra_care || []).length > 0 && (
          <Fact label="More care persons" value={o.extra_care.map((x) => `${x.name}${x.relation ? ` (${x.relation})` : ""}${phone(x)}`).join(", ")} />
        )}
      </dl>
    </section>
  );
}
