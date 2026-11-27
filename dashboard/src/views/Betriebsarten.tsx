import { useEffect, useState } from "react";
import { get } from "../api";
import type { DataPointRecord, ModelInfo } from "../api";
import { MODEL_TEXT, MODE_TEXT, deltaE, ml, num, when } from "../format";
import { useLive } from "../live";
import { CommandButton, Facts, LiquidBars, Prompt, Section, Swatch } from "../parts/basics";
import { RunChart, RunStage } from "../parts/RunStage";

const POINT_SOURCE: Record<string, string> = {
  plan: "Erfassungsplan",
  random: "zufällig",
  manual: "von Hand",
  mix: "Mischvorgang",
  selftest: "Selbsttest",
};

interface Points {
  total: number;
  series: number;
  data_points: DataPointRecord[];
}

function usePolled<T>(path: string, key: unknown): T | null {
  const [data, setData] = useState<T | null>(null);
  useEffect(() => {
    let stale = false;
    get<T>(path)
      .then((result) => !stale && setData(result))
      .catch(() => undefined);
    return () => {
      stale = true;
    };
  }, [path, key]);
  return data;
}

function DataCapture() {
  const { status, info } = useLive();
  const session = status.data_capture;
  const [series, setSeries] = useState("");
  const [random, setRandom] = useState(false);
  const [stir, setStir] = useState("");
  const [manual, setManual] = useState<string[]>(info.channels.map(() => ""));
  const points = usePolled<Points>("/api/data-points?limit=8", session?.points_total ?? status.mode);

  const amounts = manual.map((text) => (text.trim() === "" ? 0 : Number(text.replace(",", "."))));
  const manualOk = amounts.every((v) => Number.isFinite(v) && v >= 0) && amounts.some((v) => v > 0);
  const stirSeconds = stir.trim() === "" ? 0 : Number(stir.replace(",", "."));
  const stirOk = Number.isFinite(stirSeconds) && stirSeconds >= 0;
  const stored = points && (
    <Facts
      items={[
        `${points.total} Datenpunkte gespeichert`,
        points.total > 0 && `${points.series} ${points.series === 1 ? "Becher" : "Becher"}`,
      ]}
    />
  );

  if (session === null) {
    return (
      <Section title="Datenerfassung" facts={stored}>
        <p className="text">
          Dosiert Mischungen, misst sie und speichert Rezept und Messwert als Datenpunkt. Mehrere
          Zugaben kommen nacheinander in denselben Becher. Aus diesen Punkten entsteht das Mischmodell.
        </p>
        <div className="form-row">
          <label className="input-label input-label-wide">
            Name der Sitzung (freiwillig)
            <input
              className="input"
              value={series}
              maxLength={60}
              placeholder="zum Beispiel reihe-1"
              onChange={(event) => setSeries(event.target.value)}
            />
          </label>
          <CommandButton
            command="start_data_capture"
            kind="primary"
            args={() => ({ random, ...(series.trim() ? { series: series.trim() } : {}) })}
          >
            Datenerfassung starten
          </CommandButton>
        </div>
        <label className="check">
          <input type="checkbox" checked={random} onChange={(event) => setRandom(event.target.checked)} />
          <span>
            Zufällige Zugaben statt Erfassungsplan. Der Plan füllt die Becher verschieden voll und gibt
            jede Farbe auch einzeln in Wasser, das braucht das Modell.
          </span>
        </label>
        {status.calibrated.sensor === null && (
          <p className="facts">
            <span className="attention">Sensor nicht kalibriert</span> · Datenerfassung ist erst nach
            der Sensorkalibrierung möglich
          </p>
        )}
      </Section>
    );
  }

  return (
    <Section
      title="Datenerfassung"
      facts={
        <Facts
          items={[
            `Becher ${session.cup_number}`,
            `${session.points_in_cup} Punkte in diesem Becher`,
            `${session.points_total} in dieser Sitzung`,
            session.steps_left_in_cup !== null &&
              `noch ${session.steps_left_in_cup} ${session.steps_left_in_cup === 1 ? "Zugabe" : "Zugaben"} laut Plan`,
            `${ml(session.room_ml)} frei`,
            <span className={status.busy ? "attention" : undefined}>{status.state}</span>,
          ]}
        />
      }
    >
      {status.prompt === "cup_change" && (
        <Prompt>
          {session.source === "plan" ? "Dieser Becher ist fertig." : "Der Becher ist voll."} {status.prompt_text}.{" "}
          <CommandButton command="confirm_cup_change" kind="primary">
            Becher gewechselt
          </CommandButton>
        </Prompt>
      )}
      <div className="capture-grid">
        <div>
          <p className="label">Im Becher laut Buchführung</p>
          <LiquidBars volumes={status.cup_ml} scale={info.limits.max_volume_ml} />
          {status.last_measurement && (
            <p className="with-swatch">
              <Swatch hex={status.last_measurement.hex} size="m" /> Letzte Messung{" "}
              {status.last_measurement.hex}
              <span className="muted">
                L {num(status.last_measurement.L, 1)} · a {num(status.last_measurement.a, 1)} · b{" "}
                {num(status.last_measurement.b, 1)}
              </span>
            </p>
          )}
        </div>
        <div>
          <p className="label">Nächste Zugabe</p>
          <div className="actions">
            <CommandButton command="add_data_point" kind="primary">
              {session.source === "plan" ? "Nächste Zugabe des Plans dosieren" : "Zufällige Zugabe dosieren"}
            </CommandButton>
          </div>
          <p className="label">Oder Mengen in ml vorgeben</p>
          <div className="quintet">
            {info.channels.map((channel) => (
              <label key={channel.index} className="input-label">
                {channel.label}
                <input
                  className="input"
                  inputMode="decimal"
                  placeholder="0"
                  value={manual[channel.index]}
                  onChange={(event) =>
                    setManual(manual.map((v, i) => (i === channel.index ? event.target.value : v)))
                  }
                />
              </label>
            ))}
          </div>
          <div className="actions">
            <CommandButton command="add_data_point" ready={manualOk} args={() => ({ additions_ml: amounts })}>
              Diese Zugabe dosieren
            </CommandButton>
          </div>
          <p className="label">Becher erneut messen, ohne Zugabe</p>
          <div className="form-row">
            <label className="input-label">
              Vorher rühren, Sekunden
              <input
                className="input input-short"
                inputMode="decimal"
                placeholder="0"
                value={stir}
                onChange={(event) => setStir(event.target.value)}
              />
            </label>
            <CommandButton command="measure_cup" ready={stirOk} args={() => ({ extra_stir_s: stirSeconds })}>
              Nur messen
            </CommandButton>
          </div>
          <p className="facts">Speichert keinen Datenpunkt · für die Wiederholmessungen T05 und T09</p>
        </div>
      </div>
      <div className="actions actions-end">
        {status.busy && (
          <CommandButton command="abort" kind="danger">
            Abbrechen
          </CommandButton>
        )}
        {status.prompt !== "cup_change" && (
          <CommandButton command="confirm_cup_change">Neuen Becher einsetzen</CommandButton>
        )}
        <CommandButton command="end_session">Datenerfassung beenden</CommandButton>
      </div>
      {points && points.data_points.length > 0 && (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Zeit</th>
                <th className="wide-only">Becher</th>
                <th>Herkunft</th>
                <th className="numeric">Inhalt</th>
                <th>Gemessen</th>
              </tr>
            </thead>
            <tbody>
              {points.data_points.map((record) => (
                <tr key={record.id}>
                  <td>{when(record.created_at, true)}</td>
                  <td className="wide-only">{record.series}</td>
                  <td>{POINT_SOURCE[record.source] ?? record.source}</td>
                  <td className="numeric">{ml(record.point.volumes_ml.reduce((a, b) => a + b, 0))}</td>
                  <td>
                    <span className="with-swatch">
                      <Swatch hex={record.point.lab.hex} /> {record.point.lab.hex}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="facts">Die letzten Datenpunkte · alle stehen im Export unter Protokoll</p>
        </div>
      )}
    </Section>
  );
}

function Selftest() {
  const { status, info } = useLive();
  const session = status.selftest;
  const [count, setCount] = useState(String(info.limits.selftest_targets));
  const targets = Number(count);
  const countOk = Number.isInteger(targets) && targets >= 1 && targets <= info.card.patches.length;

  if (session === null) {
    return (
      <Section title="Selbsttest">
        <p className="text">
          Mischt Felder der Referenzkarte nach, die im erreichbaren Farbraum liegen, jedes als
          vollständigen Vorgang in einen frischen Becher. Am Ende steht, wie nahe das Gerät jeder
          Farbe kam und wie viele Durchgänge es brauchte.
        </p>
        <div className="form-row">
          <label className="input-label">
            Anzahl Zielfarben
            <input
              className="input input-short"
              inputMode="numeric"
              value={count}
              onChange={(event) => setCount(event.target.value)}
            />
          </label>
          <CommandButton command="start_selftest" kind="primary" ready={countOk} args={() => ({ targets })}>
            Selbsttest starten
          </CommandButton>
        </div>
        {status.calibrated.sensor === null && (
          <p className="facts">
            <span className="attention">Sensor nicht kalibriert</span> · Selbsttest ist erst nach der
            Sensorkalibrierung möglich
          </p>
        )}
      </Section>
    );
  }

  const total = session.patches.length;
  const next = session.patches[session.next_index];
  const mean =
    session.results.length > 0
      ? session.results.reduce((sum, r) => sum + (r.final_delta_e ?? 0), 0) / session.results.length
      : null;
  const hits = session.results.filter((r) => r.end_reason === "reached").length;

  return (
    <Section
      title="Selbsttest"
      facts={
        <Facts
          items={[
            session.finished
              ? `${total} von ${total} Zielfarben gemischt`
              : `Zielfarbe ${Math.min(session.next_index + 1, total)} von ${total}`,
            session.results.length > 0 && `${hits} erreicht`,
            mean !== null && `mittleres ${deltaE(mean)}`,
          ]}
        />
      }
    >
      {status.prompt === "cup_change" && !status.busy && (
        <Prompt>
          {status.prompt_text}. Nächste Zielfarbe: Feld «{next}».{" "}
          <CommandButton command="confirm_cup_change" kind="primary">
            Becher gewechselt, mischen
          </CommandButton>
        </Prompt>
      )}
      {(status.busy || status.round !== null) && !session.finished && (
        <RunStage>
          <RunChart />
        </RunStage>
      )}
      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th>Feld</th>
              <th>Ziel</th>
              <th className="numeric">Durchgänge</th>
              <th>Delta E je Durchgang</th>
              <th className="numeric">Am Ende</th>
              <th>Ergebnis</th>
            </tr>
          </thead>
          <tbody>
            {session.patches.map((patch, index) => {
              const result = session.results[index];
              const lab = result?.target ?? info.card.patches.find((p) => p.name === patch)?.lab;
              return (
                <tr key={patch} className={result ? undefined : "faint"}>
                  <td>{patch}</td>
                  <td>
                    {lab && (
                      <span className="with-swatch">
                        <Swatch hex={lab.hex} /> {lab.hex}
                      </span>
                    )}
                  </td>
                  <td className="numeric">{result ? result.rounds : "–"}</td>
                  <td>{result ? result.delta_e_per_round.map((v) => num(v, 1)).join("  ") : "–"}</td>
                  <td className="numeric">{result ? num(result.final_delta_e, 1) : "–"}</td>
                  <td className={result && result.end_reason !== "reached" ? "attention" : undefined}>
                    {result ? (info.end_reason_text[result.end_reason] ?? result.end_reason) : "steht aus"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="actions actions-end">
        <CommandButton command="abort" kind={status.busy ? "danger" : "plain"}>
          {status.busy ? "Abbrechen" : "Selbsttest abbrechen"}
        </CommandButton>
        {session.finished && (
          <CommandButton command="reset" kind="primary">
            Selbsttest abschliessen
          </CommandButton>
        )}
      </div>
    </Section>
  );
}

function Model() {
  const { status } = useLive();
  // Reload when a retraining ends: the controller is idle again.
  const model = usePolled<ModelInfo>("/api/model", `${status.busy}-${status.mode}-${status.message}`);
  if (model === null) return null;
  const active = status.model ?? model.model;
  const training = status.model?.training ?? false;
  // The comparison of this session if there is one, else the stored report.
  const report = status.model?.comparison ?? model.report;
  return (
    <Section
      title="Mischmodell"
      facts={
        <Facts
          items={[
            `Im Einsatz: ${MODEL_TEXT[active.name] ?? active.name}`,
            active.fitted ? (
              "aus Messdaten erstellt"
            ) : (
              <span className="attention">geschätzt, noch nicht aus Messdaten erstellt</span>
            ),
            `${model.data_points} Datenpunkte, nötig sind mindestens ${model.min_data_points}`,
          ]}
        />
      }
    >
      <p className="text">
        Aus den gespeicherten Datenpunkten werden beide Modellvarianten neu erstellt und an
        zurückgehaltenen Punkten geprüft. Die Variante mit der kleineren mittleren Abweichung
        berechnet danach die Rezepte.
      </p>
      <div className="actions">
        <CommandButton command="retrain_model" kind="primary">
          Modell neu erstellen
        </CommandButton>
        {training && (
          <span className="facts">
            <span className="attention">Modell wird erstellt</span> · das dauert einige Sekunden, solange
            nimmt das Gerät keine Befehle an
          </span>
        )}
      </div>
      {report === null ? (
        <p className="muted">Noch kein Vergleich vorhanden. Er entsteht beim ersten Erstellen des Modells.</p>
      ) : (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Variante</th>
                <th className="numeric">Training, Mittel</th>
                <th className="numeric">Training, Maximum</th>
                <th className="numeric">Prüfung, Mittel</th>
                <th className="numeric">Prüfung, Maximum</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {report.variants.map((variant) => (
                <tr key={variant.name}>
                  <td>{MODEL_TEXT[variant.name] ?? variant.name}</td>
                  <td className="numeric">{num(variant.train.mean_delta_e, 2)}</td>
                  <td className="numeric">{num(variant.train.max_delta_e, 2)}</td>
                  <td className="numeric">
                    <strong>{num(variant.test.mean_delta_e, 2)}</strong>
                  </td>
                  <td className="numeric">{num(variant.test.max_delta_e, 2)}</td>
                  <td>{variant.name === report.chosen ? "gewählt" : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <Facts
            items={[
              "Werte in Delta E 2000 zwischen Vorhersage und Messung",
              `${report.n_points} Punkte: ${report.n_train} Training, ${report.n_test} Prüfung`,
              report.split === "series" ? "aufgeteilt nach Bechern" : "aufgeteilt nach einzelnen Punkten",
              `erstellt ${when(report.created_at)}`,
            ]}
          />
        </div>
      )}
    </Section>
  );
}

export function Betriebsarten() {
  const { status } = useLive();
  const mode = status.mode;
  const foreign = mode !== "none" && mode !== "data_capture" && mode !== "selftest";
  return (
    <div className="view">
      {foreign && (
        <p className="elsewhere">
          Gerade läuft: {MODE_TEXT[mode]}. Datenerfassung und Selbsttest sind frei, sobald das beendet
          ist. <a href={mode === "mix" ? "#/mischen" : "#/kalibrierung"}>Dorthin wechseln</a>
        </p>
      )}
      {mode !== "selftest" && <DataCapture />}
      {mode !== "data_capture" && <Selftest />}
      {mode !== "data_capture" && mode !== "selftest" && <Model />}
    </div>
  );
}
