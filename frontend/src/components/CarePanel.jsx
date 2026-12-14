import { useState } from "react";
import { api } from "../api.js";
import VoiceInput from "./VoiceInput.jsx";

const RELATIONS = ["son", "daughter", "grandson", "granddaughter", "daughter-in-law", "son-in-law", "niece", "nephew",
  "relative", "neighbour", "friend", "care volunteer"];

// What each missing detail needs, as small forms. Only the fields for that detail are shown.
const GAP_FIELDS = {
  neighbour: [["neighbour_name", "Neighbour's name", "text"]],
  medicine: [
    ["medicine_name", "Medicine", "text"],
    ["condition", "It is for (e.g. BP)", "text"],
    ["dose_per_day", "Tablets a day", "number"],
    ["tablets_left", "Tablets left at home", "number"],
  ],
  phone: [["phone", "Phone number", "tel"]],
  name_local: [["name_local", "Name in Hindi or Marathi", "text"]],
  about: [
    ["age", "Age", "number"],
    ["city", "Town or city", "text"],
  ],
};

// Profile details asked for when they're needed, and the people who help this elder.
export default function CarePanel({ elder, gaps, helpers, onChange }) {
  return (
    <div className="two-col care">
      <section aria-label="Complete their profile">
        <h3 className="section-title">Complete {elder.name}'s profile</h3>
        {gaps.length === 0 ? (
          <p className="muted">Everything Sahachar needs is here.</p>
        ) : (
          <ul className="gaps">
            {gaps.map((gap) => (
              <Gap key={gap.key} elderId={elder.id} gap={gap} onSaved={onChange} />
            ))}
          </ul>
        )}
      </section>
      <Helpers elder={elder} helpers={helpers} onChange={onChange} />
    </div>
  );
}

function Gap({ elderId, gap, onSaved }) {
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState({});
  const [error, setError] = useState(null);
  const fields = GAP_FIELDS[gap.key] || [];

  async function save(event) {
    event.preventDefault();
    const body = {};
    for (const [key, , type] of fields) {
      if (values[key] === undefined || values[key] === "") continue;
      body[key] = type === "number" ? Number(values[key]) : values[key];
    }
    try {
      await api.updateElder(elderId, body);
      setOpen(false);
      onSaved();
    } catch (err) {
      setError(err.message);
    }
  }

  // Fill these fields from a spoken description (only the keys this card needs).
  function fillFrom(found) {
    const next = { ...values };
    for (const [key] of fields) if (found[key] !== undefined) next[key] = String(found[key]);
    setValues(next);
  }

  return (
    <li className="gap">
      <div className="gap-text">
        <strong>{gap.title}</strong>
        <p>{gap.why}</p>
      </div>
      {open ? (
        <form className="gap-form" onSubmit={save}>
          {gap.key !== "phone" && (
            <VoiceInput prompt="Say it, or type below" example={gap.key === "medicine" ? "Telma 40 for BP, one a day, 20 left" : "Our neighbour is Sunita"} onFields={fillFrom} />
          )}
          <div className="fields">
            {fields.map(([key, label, type]) => (
              <label key={key}>
                {label}
                <input type={type} value={values[key] ?? ""} onChange={(e) => setValues({ ...values, [key]: e.target.value })} />
              </label>
            ))}
          </div>
          {error && <p className="form-error">{error}</p>}
          <div className="signup-actions">
            <button className="button button-primary">Save</button>
            <button type="button" className="link" onClick={() => setOpen(false)}>Later</button>
          </div>
        </form>
      ) : (
        <button className="button" onClick={() => setOpen(true)}>Add</button>
      )}
    </li>
  );
}

function Helpers({ elder, helpers, onChange }) {
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState({ name: "", email: "", relation: "" });
  const [note, setNote] = useState(null);

  async function invite(event) {
    event.preventDefault();
    try {
      const { result } = await api.addHelper(elder.id, form);
      setNote(result === "linked" ? `${form.name} can now see ${elder.name}'s page.` : `${form.name} will see ${elder.name}'s page after signing up with ${form.email}.`);
      setForm({ name: "", email: "", relation: "" });
      setAdding(false);
      onChange();
    } catch (err) {
      setNote(err.message);
    }
  }

  return (
    <section aria-label="Helpers">
      <h3 className="section-title">Who helps {elder.name}</h3>
      <ul className="helpers">
        {helpers.map((h) => (
          <li key={`${h.name}-${h.relation}`}>
            <strong>{h.name}{h.is_you ? " (you)" : ""}</strong>
            <span>
              {h.relation}
              {h.role === "primary" ? ", named on calls" : ""}
              {h.status === "invited" ? ", invited" : ""}
            </span>
          </li>
        ))}
      </ul>
      {note && <p className="notice">{note}</p>}
      {adding ? (
        <form className="gap-form" onSubmit={invite}>
          <div className="fields">
            <label>Name<input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required /></label>
            <label>Email<input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} required /></label>
            <label>
              They are {elder.name}'s
              <select value={form.relation} onChange={(e) => setForm({ ...form, relation: e.target.value })} required>
                <option value="" disabled>Choose…</option>
                {RELATIONS.map((r) => <option key={r} value={r}>{r}</option>)}
              </select>
            </label>
          </div>
          <div className="signup-actions">
            <button className="button button-primary">Add helper</button>
            <button type="button" className="link" onClick={() => setAdding(false)}>Cancel</button>
          </div>
        </form>
      ) : (
        <button className="button" onClick={() => setAdding(true)}>Add a helper</button>
      )}
    </section>
  );
}
