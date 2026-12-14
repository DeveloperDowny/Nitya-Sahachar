import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { SahacharMark } from "./Motion.jsx";

// The elder's phone, in a browser: the demo stand-in for a real phone line. Open #phone/<elder> on a phone.
// When the dashboard rings it, it rings here. Answer, and the call runs turn by turn:
//   Sahachar speaks (Sarvam's voice) -> you answer (recorded until you stop talking) -> Sarvam hears it ->
//   the same call flow as a real phone call decides the reply -> Sahachar speaks again.
// The keypad works too (1 = yes, 2 = no), as on a keypad phone.

const KEYS = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "*", "0", "#"];
const SPEECH_LANG = { hi: "hi-IN", mr: "mr-IN", en: "en-IN" };

export default function PhoneScreen({ elderId, onClose, closeLabel = "Dashboard" }) {
  const [info, setInfo] = useState(null);
  const [phase, setPhase] = useState("idle"); // idle | ringing | speaking | listening | thinking | ended
  const [lines, setLines] = useState([]); // what was said, newest last
  const [level, setLevel] = useState(0); // microphone loudness, 0..1
  const [keypadHint, setKeypadHint] = useState(false);
  const [showKeys, setShowKeys] = useState(false);
  const [typed, setTyped] = useState("");
  const [error, setError] = useState(null);
  const [startedAt, setStartedAt] = useState(null);
  const [now, setNow] = useState(Date.now());
  const [soundOn, setSoundOn] = useState(false);

  const sound = useRef(null); // { ctx, analyser, stream } once sound and mic are on
  const playing = useRef(null); // the reply being spoken, so a key press can cut it short
  const voiced = useRef(new Map()); // recording url -> decoded audio, so a line heard before plays instantly
  const listening = useRef(null); // the answer being recorded
  const turnNo = useRef(0); // each new turn makes older, unfinished ones stop quietly
  const phaseRef = useRef(phase);
  phaseRef.current = phase;

  // Watch for a ring (and keep the call's state honest) every 1.5 seconds.
  useEffect(() => {
    let stopped = false;
    async function poll() {
      const status = await api.phone(elderId).catch((err) => {
        setError(err.message);
        return null;
      });
      if (stopped || !status) return;
      setInfo(status);
      const p = phaseRef.current;
      if (status.ringing && p === "idle") setPhase("ringing");
      if (!status.ringing && p === "ringing") setPhase("idle"); // missed
    }
    poll();
    const timer = setInterval(poll, 1500);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, [elderId]);

  // The ringtone (and a buzz, where phones allow it) while ringing.
  useEffect(() => {
    if (phase !== "ringing") return;
    const stop = ringtone(sound.current?.ctx);
    navigator.vibrate?.([400, 200, 400, 1200, 400, 200, 400]);
    return () => {
      stop();
      navigator.vibrate?.(0);
    };
  }, [phase]);

  // Call timer: runs during the call, then stays at the call's length.
  useEffect(() => {
    if (!startedAt || phase === "ended") return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [startedAt, phase]);

  // Leaving the page mid-call hangs up, so the line is free for the next call.
  useEffect(() => {
    const leave = () => {
      if (["speaking", "listening", "thinking"].includes(phaseRef.current)) {
        navigator.sendBeacon?.(`/api/phone/${elderId}/hangup`);
      }
    };
    window.addEventListener("pagehide", leave);
    return () => {
      window.removeEventListener("pagehide", leave);
      leave();
    };
  }, [elderId]);

  // Sound and microphone need a tap first (browsers' rule). Answering is that tap.
  async function switchOn() {
    if (sound.current) return sound.current;
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    await ctx.resume();
    let stream = null;
    let analyser = null;
    if (info?.listens !== false) {
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
        analyser = ctx.createAnalyser();
        analyser.fftSize = 1024;
        ctx.createMediaStreamSource(stream).connect(analyser);
      } catch {
        setError("The microphone isn't available, so type your answers or use the keypad.");
      }
    }
    sound.current = { ctx, analyser, stream };
    return sound.current;
  }

  function say(who, text) {
    if (text) setLines((all) => [...all.slice(-5), { who, text, id: `${Date.now()}-${Math.random()}` }]);
  }

  // Answering a ring and calling Sahachar start the same way; only the opening differs
  // (the morning check-in, or "बोलिए?" and an open chat).
  async function answer(start = api.phoneAnswer) {
    setError(null);
    await switchOn();
    setSoundOn(true);
    setLines([]);
    setStartedAt(Date.now());
    setNow(Date.now());
    setPhase("thinking");
    try {
      runTurn(await start(elderId));
    } catch (err) {
      setError(err.message);
      setPhase("idle");
      setStartedAt(null);
    }
  }

  async function decline() {
    setPhase("idle");
    await api.phoneDecline(elderId).catch(() => {});
  }

  // One turn: speak Sahachar's reply, then listen for the answer and send it.
  async function runTurn(reply) {
    const mine = ++turnNo.current;
    say("ai", reply.text);
    setKeypadHint(reply.keypad);
    setPhase("speaking");
    await speak(reply);
    if (mine !== turnNo.current) return;
    if (reply.end) return finish();
    setPhase("listening");
    if (!sound.current?.analyser) return; // no microphone: waiting for typed text or a key
    const heard = await record();
    if (mine !== turnNo.current || heard.cancelled) return;
    send(heard.silence ? { silence: true } : { audio: heard.blob });
  }

  async function send(answerInput) {
    turnNo.current++;
    stopSpeaking();
    listening.current?.cancel();
    setPhase("thinking");
    try {
      const result = await api.phoneTurn(elderId, answerInput);
      if (answerInput.digit) say("elder", `Pressed ${answerInput.digit}`);
      else if (answerInput.silence) say("event", "(no answer)");
      else say("elder", result.heard || "(couldn't hear that)");
      runTurn(result.reply);
    } catch (err) {
      setError(err.message);
      finish();
    }
  }

  // Speak a reply: Sarvam's recording of each line, one after another. Lines heard before are already on the
  // phone (decoded once), so a repeated question costs nothing. Without recordings, the browser's own voice reads it.
  function speak(reply) {
    stopSpeaking();
    if (!reply.text) return Promise.resolve();
    return new Promise(async (done) => {
      let stopped = false;
      let current = null;
      playing.current = { stop: () => { stopped = true; current?.stop(); done(); } };
      const ctx = sound.current?.ctx;
      const urls = reply.audio_urls || [];
      if (urls.length && ctx) {
        try {
          const buffers = await Promise.all(urls.map((url) => decoded(ctx, url)));
          for (const buffer of buffers) {
            if (stopped) return;
            await new Promise((next) => {
              const source = ctx.createBufferSource();
              source.buffer = buffer;
              source.connect(ctx.destination);
              source.onended = next;
              current = { stop: () => { source.onended = null; try { source.stop(); } catch { /* already ended */ } next(); } };
              source.start();
            });
          }
          return done();
        } catch {
          /* fall back to the browser's voice */
        }
      }
      if (stopped) return;
      if (!window.speechSynthesis) return done();
      const utterance = new SpeechSynthesisUtterance(reply.text);
      utterance.lang = SPEECH_LANG[reply.lang] || "hi-IN";
      utterance.rate = 0.95;
      utterance.onend = done;
      utterance.onerror = done;
      current = { stop: () => { utterance.onend = null; window.speechSynthesis.cancel(); } };
      window.speechSynthesis.speak(utterance);
    });
  }

  async function decoded(ctx, url) {
    if (!voiced.current.has(url)) {
      const loading = fetch(url)
        .then((r) => r.arrayBuffer())
        .then((data) => ctx.decodeAudioData(data))
        .catch((err) => {
          voiced.current.delete(url); // try again next time
          throw err;
        });
      voiced.current.set(url, loading);
    }
    return voiced.current.get(url);
  }

  function stopSpeaking() {
    const current = playing.current;
    playing.current = null;
    current?.stop();
  }

  // Record until the person stops talking (1.3 s of quiet), or 7 s of nothing at all (silence), or 15 s.
  function record() {
    return new Promise((resolve) => {
      const { stream, analyser } = sound.current;
      const type = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"].find((t) => window.MediaRecorder?.isTypeSupported?.(t));
      const recorder = new MediaRecorder(stream, type ? { mimeType: type } : undefined);
      const chunks = [];
      recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data);
      const samples = new Float32Array(analyser.fftSize);
      const started = performance.now();
      let noise = 0.01;
      let spoke = false;
      let lastVoice = started;
      let over = false;

      const end = (result) => {
        if (over) return;
        over = true;
        clearInterval(timer);
        setLevel(0);
        listening.current = null;
        recorder.onstop = () =>
          resolve(result === "audio" ? { blob: new Blob(chunks, { type: recorder.mimeType || "audio/webm" }) } : { [result]: true });
        recorder.stop();
      };
      const timer = setInterval(() => {
        analyser.getFloatTimeDomainData(samples);
        const rms = Math.sqrt(samples.reduce((sum, v) => sum + v * v, 0) / samples.length);
        const t = performance.now() - started;
        if (t < 300) noise = Math.min(0.05, Math.max(noise, rms)); // the room's own noise, measured first
        setLevel(Math.min(1, rms / 0.12));
        if (rms > Math.max(0.02, noise * 2.5)) {
          spoke = true;
          lastVoice = performance.now();
        }
        if (spoke && performance.now() - lastVoice > 1300) end("audio");
        else if (!spoke && t > 7000) end("silence");
        else if (t > 15000) end("audio");
      }, 80);
      listening.current = { done: () => end(spoke ? "audio" : "silence"), cancel: () => end("cancelled") };
      recorder.start();
    });
  }

  async function hangUp() {
    turnNo.current++;
    stopSpeaking();
    listening.current?.cancel();
    await api.phoneHangup(elderId).catch(() => {});
    finish();
  }

  function finish() {
    setPhase("ended");
    setKeypadHint(false);
    setTimeout(() => {
      if (phaseRef.current === "ended") {
        setPhase("idle");
        setStartedAt(null);
      }
    }, 5000);
  }

  // Calls are started only from the admin dashboard (or the API). Here, one tap just lets the ring be heard
  // and asks for the microphone ahead of the call.
  async function turnOnSound() {
    setError(null);
    await switchOn();
    setSoundOn(true);
  }

  const inCall = ["speaking", "listening", "thinking"].includes(phase);
  const seconds = startedAt ? Math.max(0, Math.floor((now - startedAt) / 1000)) : 0;
  const clock = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  const caller = info?.caller || "Sahachar";

  return (
    <div className={`phone phone-${phase}`}>
      <div className="phone-body">
        <header className="phone-top">
          <button className="phone-back" onClick={onClose}>{closeLabel}</button>
          <span>{info ? `${info.elder.name}'s phone` : "Phone"}</span>
        </header>

        <section className="phone-caller" aria-live="polite">
          <div className="phone-avatar">
            <SahacharMark size={64} />
          </div>
          <h1>{phase === "idle" ? `${info?.elder.name || ""}'s phone` : caller}</h1>
          <p className="phone-sub">
            {phase === "idle" && "Waiting for the morning call"}
            {phase === "ringing" && "Incoming call · morning check-in"}
            {inCall && clock}
            {phase === "ended" && `Call ended · ${clock}`}
          </p>
        </section>

        {(inCall || phase === "ended") && (
          <section className="phone-lines" aria-label="What was said">
            {lines.map((line) => (
              <p key={line.id} className={`pl pl-${line.who}`}>{line.text}</p>
            ))}
          </section>
        )}

        {inCall && (
          <div className="phone-state" aria-live="polite">
            {phase === "speaking" && (
              <span className="ps-speaking"><i /><i /><i /><i /> {caller} is speaking</span>
            )}
            {phase === "listening" && sound.current?.analyser && (
              <span className="ps-listening">
                <b className="ps-meter" style={{ "--level": level }} /> Speak now · बोलिए
              </span>
            )}
            {phase === "listening" && !sound.current?.analyser && <span>Type your answer, or use the keypad</span>}
            {phase === "thinking" && <span className="ps-thinking"><i /><i /><i /></span>}
          </div>
        )}

        {phase === "listening" && !sound.current?.analyser && (
          <form
            className="phone-type"
            onSubmit={(e) => {
              e.preventDefault();
              if (typed.trim()) send({ text: typed.trim() });
              setTyped("");
            }}
          >
            <input value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="हाँ, दवाई ले ली" lang="hi" autoFocus />
            <button className="button">Send</button>
          </form>
        )}

        {inCall && (showKeys || keypadHint) && (
          <div className="phone-keys" role="group" aria-label="Keypad">
            {keypadHint && <p>Press 1 for yes, 2 for no</p>}
            {KEYS.map((k) => (
              <button key={k} className={keypadHint && (k === "1" || k === "2") ? "key is-hint" : "key"} onClick={() => send({ digit: k })}>
                {k}
              </button>
            ))}
          </div>
        )}

        {error && <p className="phone-error">{error}</p>}

        <footer className="phone-actions">
          {phase === "idle" && (
            <>
              <button className="call-sahachar" onClick={() => answer(api.phoneCallSahachar)}>
                <PhoneIcon /> Call Sahachar
              </button>
              <p className="phone-help">
                Call any time to talk. Leave this screen open, and Sahachar's morning call rings here too.
              </p>
              {!soundOn && (
                <button className="button" onClick={turnOnSound}>Turn on sound and microphone</button>
              )}
            </>
          )}
          {phase === "ringing" && (
            <>
              <button className="round decline" onClick={decline} aria-label="Decline"><PhoneIcon /></button>
              <button className="round accept" onClick={() => answer()} aria-label="Answer"><PhoneIcon /></button>
            </>
          )}
          {inCall && (
            <>
              <button className="round soft" onClick={() => setShowKeys((v) => !v)} aria-label="Keypad" aria-pressed={showKeys}>
                <KeypadIcon />
              </button>
              <button className="round decline" onClick={hangUp} aria-label="Hang up"><PhoneIcon /></button>
              <button
                className="round soft"
                onClick={() => listening.current?.done()}
                disabled={phase !== "listening" || !sound.current?.analyser}
                aria-label="Done speaking"
                title="Done speaking"
              >
                <DoneIcon />
              </button>
            </>
          )}
        </footer>
      </div>
    </div>
  );
}

// An Indian-style "trring trring": two short bursts of a 400 Hz tone, then a pause. Returns a stop function.
function ringtone(ctx) {
  if (!ctx) return () => {};
  let stopped = false;
  const burst = (at) => {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.frequency.value = 400;
    gain.gain.setValueAtTime(0, at);
    gain.gain.linearRampToValueAtTime(0.18, at + 0.02);
    gain.gain.setValueAtTime(0.18, at + 0.38);
    gain.gain.linearRampToValueAtTime(0, at + 0.4);
    osc.connect(gain).connect(ctx.destination);
    osc.start(at);
    osc.stop(at + 0.42);
  };
  const cycle = () => {
    if (stopped) return;
    const t = ctx.currentTime + 0.05;
    burst(t);
    burst(t + 0.6);
  };
  cycle();
  const timer = setInterval(cycle, 3000);
  return () => {
    stopped = true;
    clearInterval(timer);
  };
}

function PhoneIcon() {
  return (
    <svg viewBox="0 0 24 24" width="28" height="28" aria-hidden="true">
      <path fill="currentColor" d="M6.6 10.8a15.1 15.1 0 0 0 6.6 6.6l2.2-2.2a1 1 0 0 1 1-.25c1.1.37 2.3.57 3.6.57a1 1 0 0 1 1 1V20a1 1 0 0 1-1 1A17 17 0 0 1 3 4a1 1 0 0 1 1-1h3.5a1 1 0 0 1 1 1c0 1.25.2 2.45.57 3.57a1 1 0 0 1-.25 1z" />
    </svg>
  );
}

function KeypadIcon() {
  return (
    <svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true">
      {[0, 1, 2].map((r) => [0, 1, 2].map((c) => <circle key={`${r}${c}`} cx={6 + c * 6} cy={6 + r * 6} r="1.8" fill="currentColor" />))}
    </svg>
  );
}

function DoneIcon() {
  return (
    <svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true">
      <path d="M5 12.5l4.5 4.5L19 7.5" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
