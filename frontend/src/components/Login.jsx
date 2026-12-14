import { useEffect, useState } from "react";
import { api } from "../api.js";
import LoginHero from "./LoginHero.jsx";
import { SahacharMark } from "./Motion.jsx";
import Signup from "./Signup.jsx";

// Email + password. The test accounts are listed underneath; picking one fills the form.
export default function Login({ onLoggedIn }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [demo, setDemo] = useState([]);
  const [signingUp, setSigningUp] = useState(false);

  useEffect(() => {
    api.demoLogins().then(setDemo).catch(() => {});
  }, []);

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.login(email, password);
      onLoggedIn(await api.me());
    } catch (err) {
      setError(err.message);
    }
    setBusy(false);
  }

  if (signingUp) return <Signup onSignedUp={onLoggedIn} onCancel={() => setSigningUp(false)} />;

  return (
    <main className="login">
      <LoginHero />
      <div className="login-side">
      <div className="login-card">
        <h1>
          <SahacharMark size={34} /> Nitya Sahachar
        </h1>
        <p className="login-lede">
          Every morning Sahachar phones every elder in your care, on any phone, in their own language. Care teams see who
          needs a person today; families see how their parent is doing.
        </p>
        <form onSubmit={submit}>
          <label>
            Email
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" required />
          </label>
          <label>
            Password
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
          </label>
          {error && <p className="form-error">{error}</p>}
          <button className="button button-primary" disabled={busy}>
            {busy ? "Logging in…" : "Log in"}
          </button>
        </form>
        <p className="login-switch">
          New to Sahachar?{" "}
          <button type="button" className="link" onClick={() => setSigningUp(true)}>
            Enrol your parent
          </button>
        </p>
      </div>

      {demo.length > 0 && (
        <section className="demo-logins" aria-label="Test accounts">
          <h2>Test accounts</h2>
          <p>Pick one to fill the form.</p>
          <ul>
            {demo.map((d) => (
              <li key={d.email}>
                <button
                  type="button"
                  onClick={() => {
                    setEmail(d.email);
                    setPassword(d.password);
                  }}
                >
                  <strong>{d.who}</strong>
                  <span>
                    {d.email} / {d.password}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
      </div>
    </main>
  );
}
