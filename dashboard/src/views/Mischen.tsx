import { useMemo, useState } from "react";
import type { RoundInfo } from "../api";
import { MODE_TEXT, deltaE, ml, num, sourceText } from "../format";
import { useLive } from "../live";
import { CommandButton, Facts, LiquidBars, Section, Swatch } from "../parts/basics";
import { RunChart, RunStage } from "../parts/RunStage";

type Entry = "hex" | "rgb" | "lab";

const HEX = /^#?[0-9a-fA-F]{6}$/;

function parseNumbers(texts: string[]): number[] | null {
  const values = texts.map((text) => Number(text.replace(",", ".")));
  return texts.some((text) => text.trim() === "") || values.some((v) => !Number.isFinite(v))
    ? null
    : values;
}

function TargetEntry() {
  const [entry, setEntry] = useState<Entry>("hex");
  const [hex, setHex] = useState("");
  const [rgb, setRgb] = useState(["", "", ""]);
  const [lab, setLab] = useState(["", "", ""]);

  const body = useMemo((): { hex?: string; rgb?: number[]; lab?: number[] } | null => {
    if (entry === "hex") {
      return HEX.test(hex.trim()) ? { hex: `#${hex.trim().replace("#", "")}` } : null;
    }
    if (entry === "rgb") {
      const values = parseNumbers(rgb);
      const ok = values?.every((v) => Number.isInteger(v) && v >= 0 && v <= 255);
      return values && ok ? { rgb: values } : null;
    }
    const values = parseNumbers(lab);
    const ok =
      values !== null &&
      values[0] >= 0 &&
      values[0] <= 100 &&
      values.slice(1).every((v) => v >= -128 && v <= 127);
    return values && ok ? { lab: values } : null;
  }, [entry, hex, rgb, lab]);

  const preview =
    body === null
      ? null
      : body.hex !== undefined
        ? body.hex
        : body.rgb !== undefined
          ? `rgb(${body.rgb.join(" ")})`
          : `lab(${body.lab?.join(" ")})`;

  const triple = (
    values: string[],
    set: (next: string[]) => void,
    names: string[],
    hints: string[],
  ) => (
    <div className="triple">
      {names.map((name, index) => (
        <label key={name} className="input-label">
          {name}
          <input
            className="input"
            inputMode="decimal"
            placeholder={hints[index]}
            value={values[index]}
            onChange={(event) => set(values.map((v, i) => (i === index ? event.target.value : v)))}
          />
        </label>
      ))}
    </div>
  );

  return (
    <form className="entry" onSubmit={(event) => event.preventDefault()}>
      <div className="choice" role="radiogroup" aria-label="Art der Eingabe">
        {(["hex", "rgb", "lab"] as const).map((kind) => (
          <button
            key={kind}
            type="button"
            role="radio"
            aria-checked={entry === kind}
            className={entry === kind ? "choice-item choice-item-on" : "choice-item"}
            onClick={() => setEntry(kind)}
          >
            {{ hex: "Hex", rgb: "RGB", lab: "CIELAB" }[kind]}
          </button>
        ))}
      </div>
      <div className="entry-row">
        {entry === "hex" && (
          <label className="input-label input-label-wide">
            Farbwert
            <input
              className="input"
              placeholder="#c8a24a"
              value={hex}
              spellCheck={false}
              autoCapitalize="off"
              onChange={(event) => setHex(event.target.value)}
            />
          </label>
        )}
        {entry === "rgb" && triple(rgb, setRgb, ["R", "G", "B"], ["0–255", "0–255", "0–255"])}
        {entry === "lab" && triple(lab, setLab, ["L", "a", "b"], ["0–100", "−128–127", "−128–127"])}
        <span
          className={preview === null ? "preview preview-empty" : "preview"}
          style={preview === null ? undefined : { background: preview }}
          aria-hidden="true"
        />
      </div>
      <CommandButton
        command="set_target"
        kind="primary"
        type="submit"
        ready={body !== null}
        args={() => body}
      >
        Rezept berechnen
      </CommandButton>
    </form>
  );
}

function Candidates() {
  const { status } = useLive();
  if (status.candidates.length === 0) return null;
  return (
    <div className="candidates">
      <p className="label">Farben des Gegenstands, zum Wählen antippen</p>
      <div className="candidate-list">
        {status.candidates.map((colour, index) => {
          const chosen = status.target_source === "camera" && status.target?.hex === colour.lab.hex;
          return (
            <CommandButtonSwatch
              key={`${colour.lab.hex}-${index}`}
              index={index}
              hex={colour.lab.hex}
              share={colour.share}
              chosen={chosen}
            />
          );
        })}
      </div>
    </div>
  );
}

function CommandButtonSwatch({
  index,
  hex,
  share,
  chosen,
}: {
  index: number;
  hex: string;
  share: number;
  chosen: boolean;
}) {
  const { can, run } = useLive();
  return (
    <button
      type="button"
      className={chosen ? "candidate candidate-on" : "candidate"}
      disabled={!can("select_colour")}
      aria-pressed={chosen}
      onClick={() => run("select_colour", { index })}
    >
      <span className="candidate-colour" style={{ background: hex }} />
      <span className="candidate-text">
        {hex}
        <span className="muted"> · {num(share * 100, 0)} %</span>
      </span>
    </button>
  );
}

function RecipePanel() {
  const { status, info } = useLive();
  const recipe = status.recipe;
  if (recipe === null) return null;
  const limits = info.limits;
  return (
    <Section
      title="Rezept"
      facts={
        <Facts
          items={[
            `Erstmischung ${ml(recipe.volumes_ml.reduce((a, b) => a + b, 0), 0)}`,
            <span className={recipe.reachable ? undefined : "bad"}>
              erwartete Abweichung {deltaE(recipe.expected_delta_e)}
            </span>,
            status.target_source && sourceText(status.target_source),
          ]}
        />
      }
    >
      <LiquidBars volumes={recipe.volumes_ml} scale={limits.first_mix_ml} />
      {!recipe.reachable && (
        <p className="refusal" role="alert">
          <strong>Diese Farbe ist nicht erreichbar.</strong> Die beste Mischung weicht um Delta E{" "}
          {num(recipe.expected_delta_e, 1)} ab, erlaubt sind höchstens {num(limits.unreachable_delta_e, 1)}.
          Der Vorgang wird nicht gestartet. Bitte eine andere Zielfarbe wählen.
        </p>
      )}
      {recipe.reachable && status.calibrated.sensor === null && (
        <p className="refusal" role="alert">
          Der Farbsensor ist noch nicht kalibriert. Ohne Kalibrierung lässt sich die Mischung nicht messen.
        </p>
      )}
    </Section>
  );
}

function Rounds({ rounds }: { rounds: RoundInfo[] }) {
  const { info } = useLive();
  if (rounds.length === 0) return null;
  return (
    <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>
            <th>Durchgang</th>
            {info.channels.map((c) => (
              <th key={c.index} className="numeric">
                {c.label}
              </th>
            ))}
            <th className="numeric">Becher</th>
            <th>Gemessen</th>
            <th className="numeric">Delta E</th>
          </tr>
        </thead>
        <tbody>
          {rounds.map((round) => (
            <tr key={round.number}>
              <td>{round.number}</td>
              {round.dosed_ml.map((v, i) => (
                <td key={i} className={v > 0 ? "numeric" : "numeric faint"}>
                  {num(v, 1)}
                </td>
              ))}
              <td className="numeric">{num(round.cup_ml.reduce((a, b) => a + b, 0), 1)}</td>
              <td>
                {round.measured ? (
                  <span className="with-swatch">
                    <Swatch hex={round.measured.hex} /> {round.measured.hex}
                  </span>
                ) : (
                  <span className="muted">nicht gemessen</span>
                )}
              </td>
              <td className="numeric">{num(round.delta_e, 1)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="facts">Zugaben je Durchgang in ml</p>
    </div>
  );
}

export function Mischen() {
  const { status, info } = useLive();
  const state = status.state;

  if (status.mode !== "none" && status.mode !== "mix") {
    const where = status.mode === "data_capture" || status.mode === "selftest" ? "betriebsarten" : "kalibrierung";
    return (
      <div className="view">
        <p className="elsewhere">
          Gerade läuft: {MODE_TEXT[status.mode]}. Der Mischbetrieb ist frei, sobald das beendet ist.{" "}
          <a href={`#/${where}`}>Dorthin wechseln</a>
        </p>
      </div>
    );
  }

  const choosing = state === "Leerlauf" || state === "Erfassen" || state === "Auswahl" || state === "Rezept";
  const done = state === "Fertig";
  const reached = status.end_reason === "reached";
  const working = status.busy && !choosing;

  return (
    <div className="view view-mix">
      <RunStage>
        <Rounds rounds={status.history} />
      </RunStage>

      <div className="side">
        {done && (
          <div className="result">
            <p className={reached ? "result-title good" : "result-title attention"}>{status.reason_text}</p>
            <Facts
              items={[
                deltaE(status.last_delta_e),
                `Grenzwert ${num(info.limits.delta_e_limit, 1)}`,
                `${status.history.length} ${status.history.length === 1 ? "Durchgang" : "Durchgänge"}`,
                `${ml(status.cup_total_ml)} im Becher`,
              ]}
            />
            <p className="muted">Becher entnehmen, dann ist das Gerät bereit für die nächste Farbe.</p>
            <CommandButton command="reset" kind="primary">
              Neuer Vorgang
            </CommandButton>
          </div>
        )}
        <RunChart />
        {choosing && (
          <Section title="Zielfarbe">
            <div className="capture">
              <CommandButton command="capture">Gegenstand in der Fotobox erfassen</CommandButton>
              {status.calibrated.camera === null && (
                <p className="facts">
                  <span className="attention">Kamera nicht kalibriert</span> · Erfassen ist erst nach der
                  Kamerakalibrierung möglich
                </p>
              )}
            </div>
            <Candidates />
            <p className="label">Oder direkt eingeben</p>
            <TargetEntry />
          </Section>
        )}

        {(choosing || working) && <RecipePanel />}

        {state === "Rezept" && !status.busy && (
          <div className="actions">
            <CommandButton command="start_mix" kind="primary">
              Mischen starten
            </CommandButton>
            <CommandButton command="abort">Verwerfen</CommandButton>
          </div>
        )}

        {working && (
          <div className="actions">
            <CommandButton command="abort" kind="danger">
              Vorgang abbrechen
            </CommandButton>
          </div>
        )}
      </div>
    </div>
  );
}
