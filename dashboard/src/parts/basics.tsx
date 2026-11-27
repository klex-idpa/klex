import { useState } from "react";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import type { Lab, Volumes } from "../api";
import { LIQUID_HEX, inkOn, joinFacts, ml, num } from "../format";
import { useLive } from "../live";

/** The muted line of facts used instead of status badges. */
export function Facts({ items }: { items: (ReactNode | false | null | undefined)[] }) {
  const shown = items.filter((item) => item !== false && item !== null && item !== undefined);
  return (
    <p className="facts">
      {shown.map((item, index) => (
        <span key={index}>
          {index > 0 && (
            <span className="sep" aria-hidden="true">
              {" · "}
            </span>
          )}
          {item}
        </span>
      ))}
    </p>
  );
}

interface CommandButtonProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, "onClick"> {
  command: string;
  /** Arguments of the command; a function is read at the moment of the click. */
  args?: unknown | (() => unknown);
  kind?: "primary" | "plain" | "danger";
  /** Extra condition on top of what the controller allows. */
  ready?: boolean;
  onDone?: () => void;
}

/** A button that is enabled only while the controller allows its command. */
export function CommandButton({
  command,
  args,
  kind = "plain",
  ready = true,
  onDone,
  children,
  ...rest
}: CommandButtonProps) {
  const { can, run } = useLive();
  const [sending, setSending] = useState(false);
  const click = async () => {
    setSending(true);
    const ok = await run(command, typeof args === "function" ? args() : args);
    setSending(false);
    if (ok) onDone?.();
  };
  return (
    <button
      type="button"
      className={`button button-${kind}`}
      disabled={!can(command) || !ready || sending}
      onClick={click}
      {...rest}
    >
      {children}
    </button>
  );
}

export function Swatch({ hex, size = "s", label }: { hex: string; size?: "s" | "m"; label?: string }) {
  return (
    <span
      className={`swatch swatch-${size}`}
      style={{ background: hex }}
      role="img"
      aria-label={label ?? `Farbe ${hex}`}
    />
  );
}

/** Target and measurement side by side, touching, so the edge can be judged. */
export function ColourPair({
  target,
  measured,
  measuredNote,
}: {
  target: Lab | null;
  measured: Lab | null;
  measuredNote?: string;
}) {
  return (
    <div className="pair">
      <ColourField title="Soll" lab={target} empty="Noch keine Zielfarbe" />
      <ColourField title="Ist" lab={measured} empty={measuredNote ?? "Noch nicht gemessen"} />
    </div>
  );
}

function ColourField({ title, lab, empty }: { title: string; lab: Lab | null; empty: string }) {
  const ink = lab === null ? undefined : inkOn(lab.hex);
  return (
    <div
      className={lab === null ? "field field-empty" : "field"}
      style={lab === null ? undefined : { background: lab.hex, color: ink }}
    >
      <span className="field-title">{title}</span>
      {lab === null ? (
        <span className="field-note">{empty}</span>
      ) : (
        <span className="field-note" key={lab.hex}>
          {lab.hex}
          <br />L {num(lab.L, 0)} · a {num(lab.a, 0)} · b {num(lab.b, 0)}
        </span>
      )}
    </div>
  );
}

/** Five amounts as bars on a common scale, with the liquid names. */
export function LiquidBars({ volumes, scale }: { volumes: Volumes; scale?: number }) {
  const { info } = useLive();
  const max = scale ?? Math.max(...volumes, 1);
  return (
    <ul className="bars">
      {info.channels.map((channel) => {
        const value = volumes[channel.index] ?? 0;
        return (
          <li key={channel.index} className={value > 0 ? "bar-row" : "bar-row bar-row-zero"}>
            <span className="bar-name">{channel.label}</span>
            <span className="bar-track">
              <span
                className="bar-fill"
                style={{
                  width: `${Math.min(100, (value / max) * 100)}%`,
                  background: LIQUID_HEX[channel.name] ?? "#888",
                }}
              />
            </span>
            <span className="bar-value">{ml(value)}</span>
          </li>
        );
      })}
    </ul>
  );
}

/** Delta E of every round against the limit (F42). */
export function DeltaChart({ values, limit }: { values: (number | null)[]; limit: number }) {
  const { info } = useLive();
  const slots = info.limits.max_rounds;
  const top = Math.max(limit * 1.25, ...values.map((v) => v ?? 0)) * 1.15;
  const width = 320;
  const height = 110;
  const pad = { left: 4, right: 4, top: 8, bottom: 20 };
  const inner = height - pad.top - pad.bottom;
  const step = (width - pad.left - pad.right) / slots;
  const y = (value: number) => pad.top + inner - (value / top) * inner;
  const summary = values
    .map((v, i) => `Durchgang ${i + 1}: ${v === null ? "nicht gemessen" : num(v, 1)}`)
    .join(", ");
  return (
    <figure className="chart">
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`Delta E je Durchgang. ${summary}`}>
        {Array.from({ length: slots }, (_, index) => {
          const value = values[index];
          const x = pad.left + index * step + step * 0.2;
          const barWidth = step * 0.6;
          return (
            <g key={index}>
              {value !== null && value !== undefined && (
                <>
                  <rect
                    className={value <= limit ? "chart-bar chart-bar-ok" : "chart-bar"}
                    x={x}
                    y={y(value)}
                    width={barWidth}
                    height={Math.max(1, pad.top + inner - y(value))}
                  />
                  <text className="chart-value" x={x + barWidth / 2} y={y(value) - 3}>
                    {num(value, 1)}
                  </text>
                </>
              )}
              <text className="chart-tick" x={x + barWidth / 2} y={height - 5}>
                {index + 1}
              </text>
            </g>
          );
        })}
        <line className="chart-limit" x1={pad.left} x2={width - pad.right} y1={y(limit)} y2={y(limit)} />
        <line className="chart-base" x1={pad.left} x2={width - pad.right} y1={pad.top + inner} y2={pad.top + inner} />
      </svg>
      <figcaption className="facts">
        {joinFacts(["Delta E je Durchgang", `Linie: Grenzwert ${num(limit, 1)}`])}
      </figcaption>
    </figure>
  );
}

export function Section({
  title,
  facts,
  children,
  id,
}: {
  title: string;
  facts?: ReactNode;
  children: ReactNode;
  id?: string;
}) {
  return (
    <section className="section" id={id}>
      <header className="section-head">
        <h2>{title}</h2>
        {facts}
      </header>
      {children}
    </section>
  );
}

/** A request to the user: what to do at the device before the next step. */
export function Prompt({ children }: { children: ReactNode }) {
  return (
    <p className="prompt" role="status">
      {children}
    </p>
  );
}
