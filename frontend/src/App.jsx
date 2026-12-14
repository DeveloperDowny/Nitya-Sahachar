import { useEffect, useState } from "react";
import { api } from "./api.js";
import AddElder from "./components/AddElder.jsx";
import ElderPage from "./components/ElderPage.jsx";
import Login from "./components/Login.jsx";
import Overview from "./components/Overview.jsx";
import PhoneScreen from "./components/PhoneScreen.jsx";
import { SahacharMark } from "./components/Motion.jsx";
import Setup from "./components/Setup.jsx";

// Who is logged in decides what they see:
// - admin:  the programme's care coordinator: today's worklist and the whole cohort, enrolling, and Setup
// - helper: nobody yet -> "Who will Sahachar call?"; one person -> their page; several -> the list
// - elder:  their own phone screen, where Sahachar's call rings (no link needed)
// - anyone:  #phone/<elder> is that elder's phone screen too
// The view lives in the address (#people, #setup, #add, #elder/kaushalya) so a link opens it directly.
export default function App() {
  const [user, setUser] = useState(undefined); // undefined = checking, null = logged out
  const [view, setView] = useState(viewFromAddress());

  useEffect(() => {
    api.me().then(setUser).catch(() => setUser(null));
  }, []);

  useEffect(() => {
    const onHash = () => setView(viewFromAddress());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const go = (next) => {
    window.location.hash = next;
  };

  if (user === undefined) return <Loading />;
  if (user === null) return <Login onLoggedIn={setUser} />;

  const isAdmin = user.role === "admin";
  const mine = user.elder_ids || [];
  const openId = view.startsWith("elder/") ? view.slice(6) : null;

  let page;
  if (isAdmin) page = openId ? "elder" : view === "setup" ? "setup" : view === "add" ? "add" : "people";
  else if (view === "add" || mine.length === 0) page = "add";
  else if (openId || mine.length === 1) page = "elder";
  else page = "people";
  const elderId = openId || (!isAdmin && mine.length === 1 ? mine[0] : null);

  async function logout() {
    await api.logout().catch(() => {});
    window.location.hash = "";
    setUser(null);
  }

  // An elder's own login opens their phone screen straight away: no link to type, nothing else to find.
  if (user.role === "elder") {
    return <PhoneScreen elderId={user.elder_ids[0]} onClose={logout} closeLabel="Log out" />;
  }

  // The elder's phone screen (#phone/kaushalya): full screen, no dashboard around it.
  if (view.startsWith("phone/")) {
    const id = view.slice(6);
    return <PhoneScreen key={id} elderId={id} onClose={() => go(`elder/${id}`)} />;
  }

  async function added(id) {
    setUser(await api.me()); // the new person is now in my list
    go(`elder/${id}`);
  }

  if (page === "add") {
    return (
      <div className="page">
        <Header user={user} onLogout={logout} />
        <AddElder onAdded={added} onCancel={isAdmin ? () => go("people") : mine.length ? () => go("") : null} />
      </div>
    );
  }

  return (
    <div className="page">
      <Header user={user} onLogout={logout}>
        {isAdmin ? (
          <nav className="tabs" aria-label="Sections">
            <button className={page !== "setup" ? "tab is-on" : "tab"} onClick={() => go("people")}>Cohort</button>
            <button className={page === "setup" ? "tab is-on" : "tab"} onClick={() => go("setup")}>Setup</button>
          </nav>
        ) : (
          <nav className="tabs" aria-label="Sections">
            {mine.length > 1 && (
              <button className={page === "people" ? "tab is-on" : "tab"} onClick={() => go("people")}>My people</button>
            )}
            {page !== "people" && <button className="tab" onClick={() => go("add")}>Add someone</button>}
          </nav>
        )}
      </Header>

      {page === "people" && <Overview isAdmin={isAdmin} org={user.org} onOpen={(id) => go(`elder/${id}`)} onAdd={() => go("add")} />}
      {page === "setup" && <Setup />}
      {page === "elder" && elderId && (
        <ElderPage
          key={elderId}
          elderId={elderId}
          isAdmin={isAdmin}
          onBack={isAdmin || mine.length > 1 ? () => go("people") : null}
        />
      )}

      <footer className="footnote">
        Sahachar never gives medical advice: it notices, asks and connects. Calls to 112 and Elderline 14567 are
        simulated in this prototype.
      </footer>
    </div>
  );
}

function Header({ user, onLogout, children }) {
  return (
    <header className="masthead">
      <div className="title">
        <h1>
          <SahacharMark /> Nitya Sahachar
        </h1>
        <p>{user.org ? `${user.org} · the daily call for every elder in your care` : "The morning call for elders who live alone"}</p>
      </div>
      <div className="masthead-side">
        {children}
        <span className="who">
          {user.name}
          {user.role_label && <span className="who-role">{user.role_label}</span>}{" "}
          <button className="link" onClick={onLogout}>Log out</button>
        </span>
      </div>
    </header>
  );
}

function viewFromAddress() {
  return window.location.hash.replace(/^#/, "");
}

export function Loading({ text = "Starting Sahachar…" }) {
  return (
    <div className="loading" role="status">
      <SahacharMark size={72} />
      <p>{text}</p>
    </div>
  );
}
