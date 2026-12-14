import { useState } from "react";
import { api } from "../api.js";
import VoiceInput from "./VoiceInput.jsx";

const RELATIONS = ["son", "daughter", "grandson", "granddaughter", "daughter-in-law", "son-in-law", "niece", "nephew",
  "relative", "neighbour", "friend", "care volunteer"];

const blankMed = () => ({ name: "", condition: "", dose_per_day: "", quantity: "" });
const blankPerson = () => ({ name: "", phone: "" });
const blankExtra = () => ({ name: "", relation: "", phone: "" });

const EMPTY = {
  full_name: "", phone: "", relation: "", language: "hi", abha_id: "", address: "",
  hospitalization_reason: "", discharge_reason: "", discharge_date: "", name_local: "", age: "", city: "",
};

// The form opens filled with a sample patient so a demo needs no typing. Edit anything, or press "Clear the form".
const SAMPLE = {
  form: { ...EMPTY, full_name: "Shantabai Pawar", phone: "9823456701", relation: "daughter", language: "hi", abha_id: "1234",
    address: "Station Road, Beed", hospitalization_reason: "Knee replacement surgery",
    discharge_reason: "Recovering well, needs physiotherapy", discharge_date: "2026-12-10" },
  meds: [{ name: "Telma 40", condition: "BP", dose_per_day: "1", quantity: "30" },
    { name: "Calcium", condition: "bones", dose_per_day: "1", quantity: "20" }],
  carePerson: { name: "Kavita Pawar", phone: "9823456702" },
  neighbours: [{ name: "Meena Joshi", phone: "9823456703" }],
  doctor: { name: "Dr. Anil Deshmukh", phone: "9823456705" },
  extra: [{ name: "Rahul Pawar", relation: "son", phone: "9823456706" }],
};

const phoneOk = (v) => /^(?:\+?91|0)?[6-9]\d{9}$/.test((v || "").replace(/[\s-]/g, ""));
const abhaOk = (v) => (v || "").replace(/\D/g, "").length === 14;

// Onboarding at discharge. Fields marked * are compulsory. Speak about the patient to fill the first part,
// or type. Nothing is saved until every compulsory field is valid.
export default function AddElder({ onAdded, onCancel }) {
  const [form, setForm] = useState(SAMPLE.form);
  const [meds, setMeds] = useState(SAMPLE.meds);
  const [carePerson, setCarePerson] = useState(SAMPLE.carePerson);
  const [neighbours, setNeighbours] = useState(SAMPLE.neighbours);
  const [doctor, setDoctor] = useState(SAMPLE.doctor);
  const [extra, setExtra] = useState(SAMPLE.extra);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const set = (field) => (e) => setForm({ ...form, [field]: e.target.value });
  const setIn = (setter, obj, field) => (e) => setter({ ...obj, [field]: e.target.value });
  const setRow = (rows, setter, i, field) => (e) =>
    setter(rows.map((r, j) => (j === i ? { ...r, [field]: e.target.value } : r)));
  const removeRow = (rows, setter, i, min = 0) => () => rows.length > min && setter(rows.filter((_, j) => j !== i));

  // What the voice description heard goes into the matching boxes (the user checks them before saving).
  function fillFrom(fields) {
    const next = { ...form };
    for (const key of ["full_name", "relation", "language", "name_local", "age", "city", "phone"]) {
      if (fields[key] !== null && fields[key] !== undefined) next[key] = String(fields[key]);
    }
    setForm(next);
    if (fields.medicine_name) {
      setMeds([{ name: fields.medicine_name, condition: fields.condition || "", dose_per_day: fields.dose_per_day ?? "",
        quantity: fields.tablets_left ?? "" }, ...meds.slice(1)]);
    }
    if (fields.neighbour_name) setNeighbours([{ ...neighbours[0], name: fields.neighbour_name }, ...neighbours.slice(1)]);
  }

  function problems() {
    const p = [];
    if (form.full_name.trim().length < 2) p.push("Patient name is required");
    if (!form.abha_id.trim()) p.push("ABHA ID is required");
    if (carePerson.name.trim().length < 2) p.push("Primary care person's name is required");
    // everything else is optional, but a number that is typed must be 10 digits
    const numbers = [["Patient", form.phone], ["Primary care person", carePerson.phone], ["Doctor", doctor.phone],
      ...neighbours.map((n) => [`Neighbour ${n.name}`.trim(), n.phone]), ...extra.map((x) => [`Care person ${x.name}`.trim(), x.phone])];
    numbers.forEach(([who, phone]) => phone.trim() && !phoneOk(phone) && p.push(`${who}'s phone must be 10 digits`));
    return [...new Set(p)];
  }

  function clearForm() {
    setForm(EMPTY);
    setMeds([blankMed()]);
    setCarePerson({ name: "", phone: "" });
    setNeighbours([blankPerson()]);
    setDoctor(blankPerson());
    setExtra([]);
    setError(null);
  }

  async function submit(event) {
    event.preventDefault();
    const found = problems();
    if (found.length) {
      setError(found.join(". "));
      return;
    }
    setBusy(true);
    setError(null);
    const num = (v) => (v === "" || v === null ? null : Number(v));
    const body = {
      ...form,
      age: num(form.age),
      medicines: meds.filter((m) => m.name.trim()).map((m) => ({ ...m, dose_per_day: num(m.dose_per_day), quantity: num(m.quantity) })),
      care_person: carePerson,
      neighbours: neighbours.filter((n) => n.name.trim() || n.phone.trim()),
      doctor,
      extra_care: extra.filter((x) => x.name.trim() || x.phone.trim()),
    };
    if (body.age === null) delete body.age;
    try {
      const { id } = await api.onboard(body);
      onAdded(id);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <main className="add-elder">
      <form className="signup-card onboarding" onSubmit={submit} noValidate>
        <h1>Onboard a patient</h1>
        <p className="login-lede">
          Fill this in at discharge so Sahachar can call, remind and raise an alert with everything a responder needs.
          Only the fields marked <span className="req">*</span> are compulsory; the rest can be added later.
        </p>

        <VoiceInput
          prompt="Speak about them"
          example="My mother Kaushalya Patil, 72, lives in Jalna, speaks Hindi, takes Telma 40 for BP once a day"
          onFields={fillFrom}
        />

        <fieldset>
          <legend>Patient info</legend>
          <div className="fields">
            <Field label="Patient name *" value={form.full_name} onChange={set("full_name")} />
            <Field label="Patient phone no." type="tel" value={form.phone} onChange={set("phone")} placeholder="+91 98765 43210" />
            <label>
              You are their
              <select value={form.relation} onChange={set("relation")}>
                <option value="" disabled>Choose…</option>
                {RELATIONS.map((r) => <option key={r} value={r}>{r}</option>)}
              </select>
            </label>
            <label>
              Sahachar speaks
              <select value={form.language} onChange={set("language")}>
                <option value="hi">Hindi</option>
                <option value="mr">Marathi</option>
              </select>
            </label>
            <Field label="ABHA ID *" value={form.abha_id} onChange={set("abha_id")} placeholder="12-3456-7890-1234" inputMode="numeric" />
            <Field label="Address" value={form.address} onChange={set("address")} placeholder="House, street, town, pin" />
            <Field label="Reason for hospitalization" value={form.hospitalization_reason} onChange={set("hospitalization_reason")} placeholder="e.g. Knee replacement" />
            <Field label="Reason for discharge / condition at discharge" value={form.discharge_reason} onChange={set("discharge_reason")} placeholder="e.g. Recovering well, needs rest" />
            <Field label="Discharge date" type="date" value={form.discharge_date} onChange={set("discharge_date")} />
            <Field label="Name in Hindi or Marathi" value={form.name_local} onChange={set("name_local")} placeholder="e.g. कौशल्या" />
            <Field label="Age" type="number" min={50} max={110} value={form.age} onChange={set("age")} />
            <Field label="Town or city" value={form.city} onChange={set("city")} />
          </div>
        </fieldset>

        <fieldset>
          <legend>Medicines and their quantity</legend>
          {meds.map((m, i) => (
            <div className="fields row-fields" key={i}>
              <Field label={"Medicine"} value={m.name} onChange={setRow(meds, setMeds, i, "name")} placeholder="e.g. Telma 40" />
              <Field label="It is for" value={m.condition} onChange={setRow(meds, setMeds, i, "condition")} placeholder="e.g. BP" />
              <Field label="Tablets a day" type="number" min={1} max={4} value={m.dose_per_day} onChange={setRow(meds, setMeds, i, "dose_per_day")} />
              <Field label="Quantity (tablets)" type="number" min={0} max={300} value={m.quantity} onChange={setRow(meds, setMeds, i, "quantity")} />
              {meds.length > 1 && <button type="button" className="link" onClick={removeRow(meds, setMeds, i, 1)}>Remove</button>}
            </div>
          ))}
          <button type="button" className="link more-link" onClick={() => setMeds([...meds, blankMed()])}>+ Add another medicine</button>
        </fieldset>

        <fieldset>
          <legend>Primary care person (care worker or relative) *</legend>
          <div className="fields">
            <Field label="Name *" value={carePerson.name} onChange={setIn(setCarePerson, carePerson, "name")} />
            <Field label="Phone no." type="tel" value={carePerson.phone} onChange={setIn(setCarePerson, carePerson, "phone")} />
          </div>
        </fieldset>

        <fieldset>
          <legend>Neighbours</legend>
          {neighbours.map((n, i) => (
            <div className="fields row-fields" key={i}>
              <Field label="Name" value={n.name} onChange={setRow(neighbours, setNeighbours, i, "name")} />
              <Field label="Phone no." type="tel" value={n.phone} onChange={setRow(neighbours, setNeighbours, i, "phone")} />
              {neighbours.length > 1 && <button type="button" className="link" onClick={removeRow(neighbours, setNeighbours, i, 1)}>Remove</button>}
            </div>
          ))}
          <button type="button" className="link more-link" onClick={() => setNeighbours([...neighbours, blankPerson()])}>+ Add another neighbour</button>
        </fieldset>

        <fieldset>
          <legend>Primary doctor</legend>
          <div className="fields">
            <Field label="Name" value={doctor.name} onChange={setIn(setDoctor, doctor, "name")} />
            <Field label="Phone no." type="tel" value={doctor.phone} onChange={setIn(setDoctor, doctor, "phone")} />
          </div>
        </fieldset>

        <fieldset>
          <legend>More care persons</legend>
          {extra.map((x, i) => (
            <div className="fields row-fields" key={i}>
              <Field label="Name" value={x.name} onChange={setRow(extra, setExtra, i, "name")} />
              <Field label="Relation" value={x.relation} onChange={setRow(extra, setExtra, i, "relation")} placeholder="e.g. daughter" />
              <Field label="Phone no." type="tel" value={x.phone} onChange={setRow(extra, setExtra, i, "phone")} />
              <button type="button" className="link" onClick={removeRow(extra, setExtra, i)}>Remove</button>
            </div>
          ))}
          <button type="button" className="link more-link" onClick={() => setExtra([...extra, blankExtra()])}>+ Add a care person</button>
        </fieldset>

        {error && <p className="form-error">{error}</p>}
        <div className="signup-actions">
          <button className="button button-primary" disabled={busy}>
            {busy ? "Saving…" : "Start the morning calls"}
          </button>
          <button type="button" className="link" onClick={clearForm}>
            Clear the form
          </button>
          {onCancel && (
            <button type="button" className="link" onClick={onCancel}>
              Cancel
            </button>
          )}
        </div>
      </form>
    </main>
  );
}

function Field({ label, ...input }) {
  return (
    <label>
      {label}
      <input {...input} />
    </label>
  );
}
