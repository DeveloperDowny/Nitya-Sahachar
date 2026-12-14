// The login page's story in one moving picture: a keypad phone rings in a village home,
// the call travels to the family's phone in the city, and a diya burns by the door.
export default function LoginHero() {
  return (
    <div className="hero" aria-hidden="true">
      <svg viewBox="0 0 520 300" className="hero-scene">
        {/* the morning sun rising slowly */}
        <circle className="hero-sun" cx="90" cy="70" r="26" />

        {/* village home */}
        <g className="hero-home">
          <path d="M40 250 V170 L100 125 L160 170 V250 Z" className="house" />
          <path d="M30 175 L100 120 L170 175" className="roof" />
          <rect x="88" y="200" width="24" height="50" rx="3" className="door" />
          <rect x="52" y="185" width="22" height="18" rx="2" className="window" />
          {/* diya by the door */}
          <path d="M120 246 q10 8 20 0 z" className="diya-bowl" />
          <path className="diya-flame" d="M130 244 q-5 -8 0 -16 q5 8 0 16 z" />
        </g>

        {/* the elder's keypad phone, ringing */}
        <g className="hero-keypad">
          <rect x="138" y="150" width="34" height="58" rx="7" className="handset" />
          <rect x="143" y="156" width="24" height="16" rx="2" className="lcd" />
          {[0, 1, 2].map((row) =>
            [0, 1, 2].map((col) => <circle key={`${row}${col}`} cx={147 + col * 8} cy={180 + row * 8} r="2.2" className="key" />),
          )}
          <path className="ring-wave w1" d="M178 168 a14 14 0 0 1 0 22" />
          <path className="ring-wave w2" d="M184 162 a22 22 0 0 1 0 34" />
          <path className="ring-wave w3" d="M190 156 a30 30 0 0 1 0 46" />
        </g>

        {/* the call travelling to the city */}
        <path id="call-path" className="call-path" d="M200 175 C 270 60, 340 60, 400 150" />
        <circle className="call-dot" r="6">
          <animateMotion dur="3.2s" repeatCount="indefinite" rotate="auto">
            <mpath href="#call-path" />
          </animateMotion>
        </circle>

        {/* the city and the family's phone */}
        <g className="hero-city">
          <rect x="380" y="160" width="40" height="90" className="tower" />
          <rect x="425" y="130" width="46" height="120" className="tower" />
          <rect x="476" y="180" width="30" height="70" className="tower" />
          {[0, 1, 2, 3, 4].map((i) => (
            <rect key={i} x={433 + (i % 2) * 18} y={142 + Math.floor(i / 2) * 22} width="10" height="10" className="tower-window" style={{ animationDelay: `${i * 0.6}s` }} />
          ))}
        </g>
        <g className="hero-smartphone">
          <rect x="398" y="196" width="40" height="66" rx="7" className="smartphone" />
          <rect x="403" y="204" width="30" height="20" rx="4" className="wa-bubble" />
          <rect x="403" y="228" width="22" height="12" rx="4" className="wa-bubble b2" />
        </g>

        <path d="M0 252 H520" className="ground" />
      </svg>
      <p className="hero-caption">
        Every morning, a call in their language.
        <br />
        Every day, peace of mind for the family.
      </p>
    </div>
  );
}
