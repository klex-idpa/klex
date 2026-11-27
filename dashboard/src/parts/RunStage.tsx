import type { ReactNode } from "react";
import { deltaE, ml } from "../format";
import { useLive } from "../live";
import { ColourPair, DeltaChart, Facts } from "./basics";

// The fixed order of F03, as the user sees a run pass through it.
const SEQUENCE = [
  "Erfassen",
  "Auswahl",
  "Rezept",
  "Dosieren",
  "Rühren",
  "Messen",
  "Bewerten",
  "Korrigieren",
  "Fertig",
];

/** Delta E of the rounds so far; nothing before the first measurement. */
export function RunChart() {
  const { status, info } = useLive();
  const deltas = status.history.map((round) => round.delta_e);
  if (!deltas.some((value) => value !== null)) return null;
  return <DeltaChart values={deltas} limit={info.limits.delta_e_limit} />;
}

/** State, round, Delta E and the two colour fields: the centre of a run. */
export function RunStage({ children }: { children?: ReactNode }) {
  const { status, info } = useLive();
  const running = status.round !== null;
  const limit = info.limits.delta_e_limit;
  const reached = status.last_delta_e !== null && status.last_delta_e <= limit;
  return (
    <div className="stage">
      <div className="stage-head">
        <p className="state" aria-live="polite">
          <span key={status.state} className="state-word">
            {status.state}
          </span>
        </p>
        <Facts
          items={[
            running && `Durchgang ${status.round} von ${status.max_rounds}`,
            status.last_delta_e !== null && (
              <span className={reached ? "good" : undefined}>{deltaE(status.last_delta_e)}</span>
            ),
            status.cup_total_ml > 0 && `${ml(status.cup_total_ml)} im Becher`,
            status.stopping && <span className="attention">Halt wird ausgeführt</span>,
          ]}
        />
        <ol className="rail" aria-label="Zustandsfolge">
          {SEQUENCE.map((name) => (
            <li
              key={name}
              className={name === status.state ? "rail-step rail-step-now" : "rail-step"}
              aria-current={name === status.state ? "step" : undefined}
            >
              {name}
            </li>
          ))}
        </ol>
      </div>
      <ColourPair
        target={status.target}
        measured={status.last_measurement}
        measuredNote={status.target === null ? "Noch keine Messung" : "Noch nicht gemessen"}
      />
      {children}
    </div>
  );
}
