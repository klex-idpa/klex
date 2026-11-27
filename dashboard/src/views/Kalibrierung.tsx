import { useEffect, useState } from "react";
import { get } from "../api";
import type { CalibrationEntry, Calibrations } from "../api";
import { MODE_TEXT, day, deltaE, ml, num, when } from "../format";
import { useLive } from "../live";
import { CommandButton, Facts, Prompt, Section, Swatch } from "../parts/basics";
import { Einzelfelder } from "./Einzelfelder";

function useCalibrations(): Calibrations | null {
  const { status } = useLive();
  const [data, setData] = useState<Calibrations | null>(null);
  const key = `${status.calibrated.pump}|${status.calibrated.camera}|${status.calibrated.sensor}`;
  useEffect(() => {
    let stale = false;
    get<Calibrations>("/api/calibrations")
      .then((result) => !stale && setData(result))
      .catch(() => undefined);
    return () => {
      stale = true;
    };
  }, [key]);
  return data;
}

function quality(entry: CalibrationEntry | undefined, what: string) {
  if (!entry) return <Facts items={["wird geladen"]} />;
  if (entry.active_since === null) {
    return (
      <Facts
        items={[
          <span className="attention">nicht kalibriert</span>,
          entry.unreadable && "die gespeicherte Kalibrierung ist nicht mehr lesbar",
        ]}
      />
    );
  }
  return (
    <Facts
      items={[
        `kalibriert am ${when(entry.active_since)}`,
        entry.active?.n_patches !== undefined && `${entry.active.n_patches} ${what}`,
        entry.active?.residual_delta_e !== undefined &&
          `Restfehler ${deltaE(entry.active.residual_delta_e)}`,
      ]}
    />
  );
}

function Pumps({ entry }: { entry?: CalibrationEntry }) {
  const { status, info, sim } = useLive();
  const session = status.calibration?.kind === "pump" ? status.calibration : null;
  const [amount, setAmount] = useState("");
  const measured = Number(amount.replace(",", "."));
  const amountOk = amount.trim() !== "" && Number.isFinite(measured) && measured > 0;
  const dates = entry?.channel_dates ?? [];
  const calibrated = dates.filter(Boolean).length;

  return (
    <Section
      title="Pumpen"
      facts={
        <Facts
          items={[
            entry === undefined
              ? "wird geladen"
              : calibrated === 0
                ? <span className="attention">nicht kalibriert, es gelten die Nennwerte</span>
                : `${calibrated} von ${info.channels.length} Pumpen kalibriert`,
            entry?.active_since && `zuletzt am ${when(entry.active_since)}`,
          ]}
        />
      }
    >
      {session === null ? (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Pumpe</th>
                <th className="numeric">Fördermenge</th>
                <th className="numeric wide-only">Nachlauf</th>
                <th>Kalibriert am</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {info.channels.map((channel) => {
                const flow = entry?.active?.flow_ml_per_s?.[channel.index];
                const after = entry?.active?.afterflow_ml?.[channel.index];
                const date = dates[channel.index];
                return (
                  <tr key={channel.index}>
                    <td>{channel.label}</td>
                    <td className="numeric">{date ? `${num(flow, 3)} ml/s` : "Nennwert"}</td>
                    <td className="numeric wide-only">{date ? ml(after, 2) : "–"}</td>
                    <td className={date ? undefined : "attention"}>{date ? day(date) : "noch nie"}</td>
                    <td className="cell-action">
                      <CommandButton command="start_pump_calibration" args={{ channel: channel.index }}>
                        Kalibrieren
                      </CommandButton>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="flow">
          <p className="flow-title">
            Pumpe {info.channels[session.channel ?? 0]?.label} kalibrieren
            <span className="muted"> · {status.state}</span>
          </p>
          {session.pending_run_s === null ? (
            <>
              {!status.busy && <Prompt>{status.prompt_text ?? "Messbecher unter den Dosierkopf stellen"}.</Prompt>}
              <p className="text">
                Die Pumpe läuft eine feste Zeit. Danach die geförderte Menge im Messbecher ablesen und
                eingeben. Ein langer und ein kurzer Lauf zusammen ergeben Fördermenge und Nachlauf.
              </p>
              <div className="actions">
                <CommandButton command="run_pump_calibration" kind="primary">
                  Pumpe {num(session.suggested_run_s, 0)} Sekunden laufen lassen
                </CommandButton>
                {status.busy && (
                  <CommandButton command="abort" kind="danger">
                    Abbrechen
                  </CommandButton>
                )}
              </div>
            </>
          ) : (
            <>
              <Prompt>
                Die Pumpe lief {num(session.pending_run_s, 1)} Sekunden. {status.prompt_text}.
              </Prompt>
              <form className="form-row" onSubmit={(event) => event.preventDefault()}>
                <label className="input-label">
                  Gemessene Menge in ml
                  <input
                    className="input input-short"
                    inputMode="decimal"
                    value={amount}
                    autoFocus
                    onChange={(event) => setAmount(event.target.value)}
                  />
                </label>
                <CommandButton
                  command="enter_pump_amount"
                  kind="primary"
                  type="submit"
                  ready={amountOk}
                  args={() => ({ measured_ml: measured })}
                  onDone={() => setAmount("")}
                >
                  Menge übernehmen
                </CommandButton>
              </form>
              {sim && (
                <p className="sim-hint">
                  Simulator: Im Messbecher sind {num(sim.cup_total_ml, 2)} ml.{" "}
                  <button type="button" className="link" onClick={() => setAmount(sim.cup_total_ml.toFixed(2))}>
                    Wert einsetzen
                  </button>
                </p>
              )}
            </>
          )}
          {session.runs.length > 0 && (
            <div className="table-wrap">
              <table className="table table-narrow">
                <thead>
                  <tr>
                    <th>Lauf</th>
                    <th className="numeric">Laufzeit</th>
                    <th className="numeric">Gemessen</th>
                  </tr>
                </thead>
                <tbody>
                  {session.runs.map(([seconds, amountMl], index) => (
                    <tr key={index}>
                      <td>{index + 1}</td>
                      <td className="numeric">{num(seconds, 1)} s</td>
                      <td className="numeric">{ml(amountMl, 2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <Facts
                items={[
                  `Fördermenge ${num(session.flow_ml_per_s, 3)} ml/s`,
                  `Nachlauf ${ml(session.afterflow_ml, 2)}`,
                  session.runs.length < 2 && (
                    <span className="attention">ein zweiter Lauf trennt Fördermenge und Nachlauf</span>
                  ),
                ]}
              />
            </div>
          )}
          <div className="actions actions-end">
            <CommandButton command="save_calibration" kind={session.runs.length >= 2 ? "primary" : "plain"}>
              Kalibrierung speichern
            </CommandButton>
            <CommandButton command="end_session">Beenden ohne Speichern</CommandButton>
          </div>
        </div>
      )}
    </Section>
  );
}

function Sensor({ entry }: { entry?: CalibrationEntry }) {
  const { status, info, can, run } = useLive();
  const session = status.calibration?.kind === "sensor" ? status.calibration : null;
  if (session === null) {
    return (
      <Section title="Farbsensor" facts={quality(entry, "Farbfelder")}>
        <p className="text">
          Dunkelwert, Weisswert und die Felder der Referenzkarte an der Messposition. Daraus entsteht
          die Umrechnung der Sensorkanäle nach CIELAB, auf derselben Skala wie die Kamera.
        </p>
        <div className="actions">
          <CommandButton command="start_sensor_calibration">Sensor kalibrieren</CommandButton>
        </div>
      </Section>
    );
  }
  const measured = new Set(session.patches_measured);
  const step = session.next_step;
  const allDone = step === "patch" && session.next_patch === null;
  const stepText =
    step === "dark"
      ? "Schritt 1: Dunkelwert. Die Beleuchtung des Sensors bleibt aus, es ist nichts vorzubereiten."
      : step === "white"
        ? "Schritt 2: Weisswert. Weissen Untergrund an die Messposition legen."
        : allDone
          ? "Alle Farbfelder sind gemessen."
          : `Schritt 3: Feld «${session.next_patch_name}» der Referenzkarte an die Messposition legen.`;
  return (
    <Section
      title="Farbsensor"
      facts={
        <Facts
          items={[
            "Kalibrierung läuft",
            `${measured.size} von ${session.patches_total} Feldern gemessen`,
            <span className={status.busy ? "attention" : undefined}>{status.state}</span>,
          ]}
        />
      }
    >
      <div className="flow">
        <Prompt>
          {step === "patch" && session.next_patch_lab && <Swatch hex={session.next_patch_lab.hex} size="m" />}{" "}
          {stepText}
        </Prompt>
        <div className="actions">
          <CommandButton command="measure_sensor_step" kind="primary" ready={!allDone}>
            {step === "dark" ? "Dunkelwert messen" : step === "white" ? "Weisswert messen" : "Feld messen"}
          </CommandButton>
        </div>
        <div className="card" style={{ gridTemplateColumns: `repeat(${info.card.columns}, 1fr)` }}>
          {info.card.patches.map((patch) => {
            const done = measured.has(patch.index);
            const next = step === "patch" && session.next_patch === patch.index;
            return (
              <button
                key={patch.index}
                type="button"
                className={`card-patch${done ? " card-patch-done" : ""}${next ? " card-patch-next" : ""}`}
                style={{ background: patch.lab.hex }}
                disabled={step !== "patch" || !can("measure_sensor_step")}
                title={`${patch.name}${done ? ", gemessen" : ""}`}
                aria-label={`Feld ${patch.name}${done ? ", gemessen, neu messen" : " messen"}`}
                onClick={() => run("measure_sensor_step", { patch: patch.index })}
              >
                {done && <span className="card-mark" aria-hidden="true" />}
              </button>
            );
          })}
        </div>
        <p className="facts">
          Gemessene Felder tragen einen Punkt · ein Feld antippen misst es ausser der Reihe oder neu ·
          nötig sind mindestens {info.limits.min_sensor_patches} Felder
        </p>
        <div className="actions actions-end">
          <CommandButton command="save_calibration" kind={allDone ? "primary" : "plain"}>
            Kalibrierung speichern
          </CommandButton>
          <CommandButton command="end_session">Beenden ohne Speichern</CommandButton>
        </div>
      </div>
    </Section>
  );
}

const WAY_TEXT = { patches: "mit Farbfächer (Einzelfelder)", card: "mit Referenzkarte" };

/** One quiet line if the reference states its values for another observer. */
function ReferenceNote() {
  const { info } = useLive();
  const { illuminant, observer } = info.card;
  if (illuminant === null && observer === null) return null;
  const sameLight = illuminant === null || illuminant.toUpperCase().replace(/\s/g, "") === "D65";
  const sameObserver = observer === null || /^(2|CIE ?1931)/i.test(observer.trim());
  if (sameLight && sameObserver) return null;
  const stated = [illuminant && `Lichtart ${illuminant}`, observer && `Beobachter ${observer}`]
    .filter(Boolean)
    .join(", ");
  return (
    <p className="facts">
      Die Referenz «{info.card.name}» gibt ihre Werte für {stated} an · das Gerät rechnet mit D65 und
      dem 2-Grad-Beobachter
    </p>
  );
}

function Camera({ entry }: { entry?: CalibrationEntry }) {
  const { status } = useLive();
  const session = status.calibration;
  if (session?.kind === "camera_patches") return <Einzelfelder session={session} />;
  if (session?.kind !== "camera") {
    const patchesFirst = status.camera_calibration_default !== "card";
    const fan = (
      <div className="way" key="patches">
        <p className="way-title">Mit Farbfächer (Einzelfelder)</p>
        <p className="text">
          Jeder Streifen des Farbfächers kommt einzeln an den Messort in der Fotobox und wird
          aufgenommen. Für Referenzen ohne Raster, etwa einen RAL-Fächer.
        </p>
        <div className="actions">
          <CommandButton command="start_patch_calibration" kind={patchesFirst ? "primary" : "plain"}>
            Mit Farbfächer kalibrieren
          </CommandButton>
        </div>
      </div>
    );
    const card = (
      <div className="way" key="card">
        <p className="way-title">Mit Referenzkarte</p>
        <p className="text">
          Eine einzige Aufnahme der ganzen Karte mit Raster. Die Karte muss das Bild füllen.
        </p>
        <div className="actions">
          <CommandButton command="start_camera_calibration" kind={patchesFirst ? "plain" : "primary"}>
            Mit Referenzkarte kalibrieren
          </CommandButton>
        </div>
      </div>
    );
    const way = entry?.active?.way;
    return (
      <Section
        title="Kamera"
        facts={
          <>
            {quality(entry, "Farbfelder")}
            {way && entry?.active_since && <p className="facts">Zuletzt kalibriert {WAY_TEXT[way]}</p>}
          </>
        }
      >
        <p className="text">
          Die Kalibrierung ergibt die Korrektur von Kamerawerten nach CIELAB. Nach jedem Umbau an
          Kamera oder Beleuchtung neu kalibrieren. Zwei Wege führen zum selben Ergebnis.
        </p>
        <div className="ways">{patchesFirst ? [fan, card] : [card, fan]}</div>
        <ReferenceNote />
      </Section>
    );
  }
  return (
    <Section
      title="Kamera"
      facts={
        <Facts
          items={[
            "Kalibrierung läuft",
            <span className={status.busy ? "attention" : undefined}>{status.state}</span>,
          ]}
        />
      }
    >
      <div className="flow">
        <Prompt>{status.prompt_text ?? "Referenzkarte in die Fotobox legen"}, Tür schliessen.</Prompt>
        <div className="actions">
          <CommandButton command="capture_camera_calibration" kind={session.can_save ? "plain" : "primary"}>
            {session.can_save ? "Erneut aufnehmen" : "Referenzkarte aufnehmen"}
          </CommandButton>
        </div>
        {session.residual_delta_e !== null && (
          <p className="text">
            Aufnahme ausgewertet: Restfehler <strong>{deltaE(session.residual_delta_e)}</strong> im Mittel
            über die Farbfelder.
          </p>
        )}
        <div className="actions actions-end">
          <CommandButton command="save_calibration" kind="primary">
            Kalibrierung speichern
          </CommandButton>
          <CommandButton command="end_session">Beenden ohne Speichern</CommandButton>
        </div>
      </div>
    </Section>
  );
}

export function Kalibrierung() {
  const { status } = useLive();
  const data = useCalibrations();
  const mode = status.mode;
  const foreign = mode === "mix" || mode === "data_capture" || mode === "selftest";
  return (
    <div className="view">
      {foreign && (
        <p className="elsewhere">
          Gerade läuft: {MODE_TEXT[mode]}. Kalibrieren ist möglich, sobald das Gerät im Leerlauf ist.{" "}
          <a href={mode === "mix" ? "#/mischen" : "#/betriebsarten"}>Dorthin wechseln</a>
        </p>
      )}
      {(mode === "calibrate_pump" || !mode.startsWith("calibrate")) && <Pumps entry={data?.pump} />}
      {(mode === "calibrate_sensor" || !mode.startsWith("calibrate")) && <Sensor entry={data?.sensor} />}
      {(mode.startsWith("calibrate_camera") || !mode.startsWith("calibrate")) && <Camera entry={data?.camera} />}
    </div>
  );
}
