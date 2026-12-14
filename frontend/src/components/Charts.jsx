import { useId, useState } from "react";

// Small hand-made SVG charts. Each shows ONE measure across the weeks, so the title names it (no legend).
// Motion: the area rises, the line draws itself, points pop in one by one, and hovering (or tapping) a week
// shows a value bubble that follows it.
const W = 320;
const H = 160;
const PAD = { top: 22, right: 12, bottom: 24, left: 34 };
const plotW = W - PAD.left - PAD.right;
const plotH = H - PAD.top - PAD.bottom;

// Shared frame: gridlines, labels, and a hover/tap band per week.
function Frame({ weeks, max, ticks, format, hover, setHover, label, children }) {
  const step = plotW / weeks.length;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} onMouseLeave={() => setHover(null)}>
      {ticks.map((t) => {
        const y = PAD.top + plotH - (t / max) * plotH;
        return (
          <g key={t} className="grid">
            <line x1={PAD.left} x2={W - PAD.right} y1={y} y2={y} />
            <text x={PAD.left - 6} y={y + 4} textAnchor="end">{format(t)}</text>
          </g>
        );
      })}
      {weeks.map((w, i) =>
        i % 4 === 0 || i === weeks.length - 1 ? (
          <text key={w.week} className="axis" x={PAD.left + step * (i + 0.5)} y={H - 6} textAnchor="middle">Wk {w.week}</text>
        ) : null,
      )}
      {hover !== null && (
        <line className="crosshair" x1={PAD.left + step * (hover + 0.5)} x2={PAD.left + step * (hover + 0.5)} y1={PAD.top} y2={PAD.top + plotH} />
      )}
      {children(step)}
      {weeks.map((w, i) => (
        <rect
          key={`hit-${w.week}`}
          x={PAD.left + step * i}
          y={PAD.top}
          width={step}
          height={plotH}
          fill="transparent"
          onMouseEnter={() => setHover(i)}
          onClick={() => setHover(i)}
          onFocus={() => setHover(i)}
          tabIndex={0}
          aria-label={`Week ${w.week}`}
        />
      ))}
    </svg>
  );
}

// A little rounded bubble above a point, showing its value. Re-keyed on each move so it pops again.
function Bubble({ x, y, text }) {
  const w = Math.max(34, text.length * 7 + 14);
  const left = Math.min(Math.max(x - w / 2, PAD.left), W - PAD.right - w);
  return (
    <g className="bubble-tip" style={{ transformOrigin: `${x}px ${y}px` }}>
      <rect x={left} y={y - 30} width={w} height={20} rx={6} />
      <text x={left + w / 2} y={y - 16} textAnchor="middle">{text}</text>
    </g>
  );
}

function Readout({ weeks, hover, value }) {
  const w = hover !== null ? weeks[hover] : weeks[weeks.length - 1];
  return (
    <p className="chart-readout">
      {w ? (
        <>
          <strong>{value(w) ?? "no data"}</strong> in week {w.week}
          {hover === null ? " (latest)" : ""}
        </>
      ) : (
        "No calls yet"
      )}
    </p>
  );
}

export function LineChart({ title, weeks, field, max, ticks, format }) {
  const [hover, setHover] = useState(null);
  const gradientId = useId();
  const points = weeks.map((w, i) => ({ i, v: w[field] })).filter((p) => p.v !== null && p.v !== undefined);
  return (
    <figure className="chart">
      <figcaption>{title}</figcaption>
      <Frame weeks={weeks} max={max} ticks={ticks} format={format} hover={hover} setHover={setHover} label={`${title}, week by week`}>
        {(step) => {
          const x = (i) => PAD.left + step * (i + 0.5);
          const y = (v) => PAD.top + plotH - (v / max) * plotH;
          const line = points.map((p, k) => `${k ? "L" : "M"}${x(p.i)},${y(p.v)}`).join(" ");
          const base = PAD.top + plotH;
          const area = points.length ? `${line} L${x(points[points.length - 1].i)},${base} L${x(points[0].i)},${base} Z` : "";
          const active = hover !== null ? points.find((p) => p.i === hover) : points[points.length - 1];
          return (
            <>
              <defs>
                <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#1b3a5c" stopOpacity="0.28" />
                  <stop offset="100%" stopColor="#1b3a5c" stopOpacity="0" />
                </linearGradient>
              </defs>
              <path className="area" d={area} fill={`url(#${gradientId})`} />
              <path className="line" d={line} pathLength="1" />
              {points.map((p, k) => (
                <circle key={p.i} className="point" cx={x(p.i)} cy={y(p.v)} r={2.6} style={{ animationDelay: `${0.4 + k * 0.08}s` }} />
              ))}
              {active && (
                <>
                  <circle key={`a-${active.i}`} className="dot" cx={x(active.i)} cy={y(active.v)} r={5} />
                  {hover !== null && <Bubble key={hover} x={x(active.i)} y={y(active.v)} text={String(format(active.v))} />}
                </>
              )}
            </>
          );
        }}
      </Frame>
      <Readout weeks={weeks} hover={hover} value={(w) => (w[field] === null || w[field] === undefined ? null : format(w[field]))} />
    </figure>
  );
}

export function BarChart({ title, weeks, field, format }) {
  const [hover, setHover] = useState(null);
  const max = Math.max(4, ...weeks.map((w) => w[field] || 0));
  const ticks = [0, Math.ceil(max / 2), max];
  return (
    <figure className="chart">
      <figcaption>{title}</figcaption>
      <Frame weeks={weeks} max={max} ticks={ticks} format={(t) => t} hover={hover} setHover={setHover} label={`${title}, week by week`}>
        {(step) => (
          <>
            {weeks.map((w, i) => {
              const v = w[field] || 0;
              const h = Math.max((v / max) * plotH, v > 0 ? 3 : 2);
              const bw = Math.max(4, step - 5);
              return (
                <rect
                  key={w.week}
                  className={`bar ${v > 0 ? "has-value" : "is-zero"} ${hover === i ? "is-hover" : ""}`}
                  x={PAD.left + step * i + (step - bw) / 2}
                  y={PAD.top + plotH - h}
                  width={bw}
                  height={h}
                  rx={3}
                  style={{ animationDelay: `${0.3 + i * 0.06}s` }}
                />
              );
            })}
            {hover !== null && (
              <Bubble
                key={hover}
                x={PAD.left + step * (hover + 0.5)}
                y={PAD.top + plotH - ((weeks[hover][field] || 0) / max) * plotH}
                text={String(weeks[hover][field] || 0)}
              />
            )}
          </>
        )}
      </Frame>
      <Readout weeks={weeks} hover={hover} value={(w) => format(w[field] || 0)} />
    </figure>
  );
}
