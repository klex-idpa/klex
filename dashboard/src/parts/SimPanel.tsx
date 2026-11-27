import { useState } from "react";
import { post } from "../api";
import { ml, num } from "../format";
import { useLive } from "../live";

const COMPONENTS: [string, string][] = [
  ["sensor", "Farbsensor"],
  ["camera", "Kamera"],
  ["pumps", "Pumpen"],
  ["stirrer", "Rührer"],
  ["display", "Statusdisplay"],
];

/**
 * Simulator only: the hands of the user at the virtual device. Drawn with a
 * dashed frame and named "Simulator" so that nobody takes it for a part of
 * the real dashboard.
 */
export function SimPanel() {
  const { sim, info, setNote } = useLive();
  const [open, setOpen] = useState(false);
  const [component, setComponent] = useState("sensor");
  if (sim === null) return null;

  const send = (path: string, body?: unknown) => {
    post(`/api/sim/${path}`, body).catch((error: Error) => setNote(error.message));
  };
  const faults = Object.keys(sim.faults);

  return (
    <aside className={open ? "sim sim-open" : "sim"} aria-label="Simulator">
      <button type="button" className="sim-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
        Simulator
        <span className="muted"> · {open ? "schliessen" : "nicht Teil des Geräts"}</span>
      </button>
      {open && (
        <div className="sim-body">
          <p className="sim-about">
            Simuliertes Gerät, {num(sim.speed, 0)}-fache Geschwindigkeit. Hier geschieht, was am echten
            Gerät von Hand geschieht.
          </p>

          <div className="sim-row">
            <span className="sim-name">Not-Aus</span>
            {sim.estop_pressed ? (
              <button type="button" className="button button-plain" onClick={() => send("estop", { pressed: false })}>
                Entriegeln
              </button>
            ) : (
              <button type="button" className="button button-danger" onClick={() => send("estop", { pressed: true })}>
                Not-Aus drücken
              </button>
            )}
          </div>

          <div className="sim-row">
            <span className="sim-name">Becher</span>
            <span className="sim-value">
              {sim.cup_hex && <span className="swatch swatch-s" style={{ background: sim.cup_hex }} />}{" "}
              wirklich {ml(sim.cup_total_ml, 2)}
            </span>
            <button type="button" className="button button-plain" onClick={() => send("cup")}>
              Leeren Becher einsetzen
            </button>
          </div>

          <label className="sim-row">
            <span className="sim-name">Fotobox</span>
            <select
              className="input"
              value={sim.scene === "patch" ? `patch:${sim.scene_patch}` : sim.scene}
              onChange={(event) => {
                const value = event.target.value;
                send(
                  "scene",
                  value.startsWith("patch:") ? { kind: "patch", patch: Number(value.slice(6)) } : { kind: value },
                );
              }}
            >
              <option value="object">Gegenstand mit vier Farben</option>
              {!info.card.is_list && <option value="card">Referenzkarte</option>}
              <option value="empty">leer</option>
              <option value="overexposed">Farbfeld, überbelichtet</option>
              {info.card.patches.map((patch) => (
                <option key={patch.index} value={`patch:${patch.index}`}>
                  Farbfeld {patch.name}
                </option>
              ))}
            </select>
          </label>

          <div className="sim-row">
            <span className="sim-name">Panne</span>
            <span className="sim-value">
              {sim.mishap === "flat"
                ? "Beim nächsten Weissbild liegt noch etwas in der Box"
                : sim.mishap === "patch"
                  ? "Das nächste Farbfeld ist überbelichtet"
                  : "keine geplant"}
            </span>
            <button
              type="button"
              className="button button-plain"
              onClick={() => send("mishap", { kind: sim.mishap === "flat" ? null : "flat" })}
            >
              {sim.mishap === "flat" ? "Doch nicht" : "Box nicht leer beim Weissbild"}
            </button>
            <button
              type="button"
              className="button button-plain"
              onClick={() => send("mishap", { kind: sim.mishap === "patch" ? null : "patch" })}
            >
              {sim.mishap === "patch" ? "Doch nicht" : "Nächstes Farbfeld überbelichtet"}
            </button>
          </div>

          <label className="sim-row">
            <span className="sim-name">Unter dem Sensor</span>
            <select
              className="input"
              value={sim.under_sensor ?? ""}
              onChange={(event) =>
                send("sensor", { patch: event.target.value === "" ? null : Number(event.target.value) })
              }
            >
              <option value="">Becher (leer: weisser Untergrund)</option>
              {info.card.patches.map((patch) => (
                <option key={patch.index} value={patch.index}>
                  Feld {patch.name}
                </option>
              ))}
            </select>
          </label>

          <div className="sim-row">
            <span className="sim-name">Störung</span>
            <select className="input" value={component} onChange={(event) => setComponent(event.target.value)}>
              {COMPONENTS.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                  {sim.faults[value] ? " (ausgefallen)" : ""}
                </option>
              ))}
            </select>
            {sim.faults[component] ? (
              <button type="button" className="button button-plain" onClick={() => send("fault", { component, kind: null })}>
                Beheben
              </button>
            ) : (
              <button type="button" className="button button-plain" onClick={() => send("fault", { component, kind: "missing" })}>
                Ausfallen lassen
              </button>
            )}
          </div>
          {faults.length > 0 && (
            <p className="facts">
              <span className="attention">Ausgefallen:</span>{" "}
              {faults.map((f) => COMPONENTS.find(([v]) => v === f)?.[1] ?? f).join(", ")}
            </p>
          )}

          <div className="sim-row">
            <span className="sim-name">Ausgang klemmt</span>
            <span className="sim-value">
              Lässt sich nicht mehr abschalten, nur der Not-Aus trennt die Versorgung
            </span>
            {(["pumps", "stirrer"] as const).map((component) => {
              const jammed = sim.jammed.includes(component);
              const name = component === "pumps" ? "Pumpen" : "Rührer";
              return (
                <button
                  key={component}
                  type="button"
                  className="button button-plain"
                  onClick={() => send("jam", { component, jammed: !jammed })}
                >
                  {jammed ? `${name}: Ausgang wieder lösen` : `${name}: Ausgang klemmen lassen`}
                </button>
              );
            })}
          </div>

          <label className="sim-check">
            <input
              type="checkbox"
              checked={sim.assist}
              onChange={(event) => send("assist", { enabled: event.target.checked })}
            />
            <span>
              Helfer: erledigt die Handgriffe selbst (frischer Becher, Karte oder Farbfeld in die
              Fotobox, Farbfeld unter den Sensor)
            </span>
          </label>
        </div>
      )}
    </aside>
  );
}
