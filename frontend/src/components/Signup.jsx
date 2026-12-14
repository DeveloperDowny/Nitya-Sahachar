import { useState } from "react";
import { api } from "../api.js";

// Step 1 of registration: just your account. Who Sahachar should call comes next.
export default function Signup({ onSignedUp, onCancel }) {
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (field) => (e) => setForm({ ...form, [field]: e.target.value });

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.signup(form);
      onSignedUp(await api.me());
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <main className="signup">
      <form className="signup-card signup-narrow" onSubmit={submit}>
        <h1>Create your account</h1>
        <p className="login-lede">
          Next, you'll tell us who Sahachar should call. If someone already added you as a helper, use the same email and
          you'll see them straight away.
        </p>
        <div className="fields fields-one">
          <label>
            Your name
            <input value={form.name} onChange={set("name")} required autoComplete="name" />
          </label>
          <label>
            Email
            <input type="email" value={form.email} onChange={set("email")} required autoComplete="email" />
          </label>
          <label>
            Password (8 or more characters)
            <input type="password" value={form.password} onChange={set("password")} required minLength={8} autoComplete="new-password" />
          </label>
        </div>
        {error && <p className="form-error">{error}</p>}
        <div className="signup-actions">
          <button className="button button-primary" disabled={busy}>
            {busy ? "Creating…" : "Create account"}
          </button>
          <button type="button" className="link" onClick={onCancel}>
            I already have an account
          </button>
        </div>
      </form>
    </main>
  );
}
