import { Fragment, useEffect, useState } from "react";
import { get } from "../api";
import type { EventRecord, RunRecord } from "../api";
import { joinFacts, ml, num, sourceText, when } from "../format";
import { useLive } from "../live";
import { Facts, Section, Swatch } from "../parts/basics";

const EVENT_TEXT: Record<string, string> = {
  emergency_stop: "Not-Aus",
  fault: "Störung",
  abort: "Abbruch",
};

const EVENT_TONE: Record<string, string> = {
  emergency_stop: "bad",
  fault: "bad",
  abort: "attention",
};

const RUN_MODE: Record<string, string> = { mix: "Mischbetrieb", selftest: "Selbsttest" };

const PAGE = 25;

function RunRounds({ run }: { run: RunRecord }) {
  const { info } = useLive();
  return (
    <div className="detail">
      <Facts
        items={[
          `Zielfarbe ${sourceText(run.target_source)}`,
          run.expected_delta_e !== null && `erwartete Abweichung Delta E ${num(run.expected_delta_e, 1)}`,
          run.series && `Serie ${run.series}`,
          run.finished_at && `beendet ${when(run.finished_at, true)}`,
        ]}
      />
      {run.rounds.length === 0 ? (
        <p className="muted">Kein Durchgang: Es wurde nichts dosiert.</p>
      ) : (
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
              {run.rounds.map((round) => (
                <tr key={round.id}>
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
          <p className="facts">
            {joinFacts(["Zugaben je Durchgang in ml", "Becher: Inhalt nach dem Durchgang"])} ·{" "}
            <a href={`/api/export/runs.csv?run_id=${run.id}`} download>
              Diesen Vorgang als CSV
            </a>
          </p>
        </div>
      )}
    </div>
  );
}

export function Protokoll() {
  const { status } = useLive();
  const [runs, setRuns] = useState<RunRecord[] | null>(null);
  const [events, setEvents] = useState<EventRecord[] | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [offset, setOffset] = useState(0);
  const [failed, setFailed] = useState(false);

  // A new entry appears when a run ends or the state changes, not while a
  // pump is running, so the lists follow the state rather than every push.
  const key = `${status.state}|${status.run_id}|${status.history.length}|${status.estop_pressed}`;
  useEffect(() => {
    let stale = false;
    Promise.all([
      get<{ runs: RunRecord[] }>(`/api/runs?limit=${PAGE}&offset=${offset}`),
      get<{ events: EventRecord[] }>("/api/events?limit=60"),
    ])
      .then(([r, e]) => {
        if (stale) return;
        setRuns(r.runs);
        setEvents(e.events);
        setFailed(false);
      })
      .catch(() => !stale && setFailed(true));
    return () => {
      stale = true;
    };
  }, [key, offset]);

  return (
    <div className="view">
      <Section title="Export">
        <p className="text">
          Die Protokolle als CSV-Dateien für die Tabellenkalkulation (Trennzeichen Strichpunkt).
        </p>
        <div className="actions">
          <a className="button button-plain" href="/api/export/runs.csv" download>
            Vorgänge mit Durchgängen
          </a>
          <a className="button button-plain" href="/api/export/data-points.csv" download>
            Datenpunkte
          </a>
          <a className="button button-plain" href="/api/export/events.csv" download>
            Ereignisse
          </a>
        </div>
      </Section>

      <Section title="Vorgänge" facts={<Facts items={["neueste zuerst", "Zeile antippen zeigt die Durchgänge"]} />}>
        {failed && <p className="bad">Das Protokoll konnte nicht geladen werden.</p>}
        {runs !== null && runs.length === 0 && (
          <p className="muted">
            {offset === 0 ? "Noch kein Vorgang. Der erste entsteht unter Mischen." : "Keine älteren Vorgänge."}
          </p>
        )}
        {runs !== null && runs.length > 0 && (
          <div className="table-wrap">
            <table className="table table-rows">
              <thead>
                <tr>
                  <th className="numeric">Nr.</th>
                  <th>Start</th>
                  <th>Art</th>
                  <th>Ziel</th>
                  <th>Ergebnis</th>
                  <th className="numeric">Delta E</th>
                  <th className="numeric">Durchgänge</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((run) => {
                  const good = run.end_reason === "reached";
                  const isOpen = open === run.id;
                  return (
                    <Fragment key={run.id}>
                      <tr
                        className={isOpen ? "row row-open" : "row"}
                        tabIndex={0}
                        role="button"
                        aria-expanded={isOpen}
                        onClick={() => setOpen(isOpen ? null : run.id)}
                        onKeyDown={(event) => {
                          if (event.key === "Enter" || event.key === " ") {
                            event.preventDefault();
                            setOpen(isOpen ? null : run.id);
                          }
                        }}
                      >
                        <td className="numeric">{run.id}</td>
                        <td>{when(run.started_at, true)}</td>
                        <td>{RUN_MODE[run.mode] ?? run.mode}</td>
                        <td>
                          <span className="with-swatch">
                            <Swatch hex={run.target.hex} /> {run.target.hex}
                          </span>
                        </td>
                        <td className={run.end_reason === null ? "muted" : good ? undefined : "attention"}>
                          {run.end_reason === null ? "läuft" : run.end_reason_text}
                        </td>
                        <td className="numeric">{num(run.final_delta_e, 1)}</td>
                        <td className="numeric">{run.rounds.length}</td>
                      </tr>
                      {isOpen && (
                        <tr className="row-detail">
                          <td colSpan={7}>
                            <RunRounds run={run} />
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        {runs !== null && (offset > 0 || runs.length === PAGE) && (
          <div className="actions">
            <button
              type="button"
              className="button button-plain"
              disabled={offset === 0}
              onClick={() => setOffset(Math.max(0, offset - PAGE))}
            >
              Neuere
            </button>
            <button
              type="button"
              className="button button-plain"
              disabled={runs.length < PAGE}
              onClick={() => setOffset(offset + PAGE)}
            >
              Ältere
            </button>
          </div>
        )}
      </Section>

      <Section title="Ereignisse" facts={<Facts items={["Abbrüche, Not-Aus, Störungen und Quittierungen", "neueste zuerst"]} />}>
        {events !== null && events.length === 0 && <p className="muted">Noch kein Ereignis.</p>}
        {events !== null && events.length > 0 && (
          <ul className="events">
            {events.map((event) => {
              const cup = event.details?.cup_ml as number[] | undefined;
              const total = Array.isArray(cup) ? cup.reduce((a, b) => a + b, 0) : 0;
              // The kind is named only where the message does not say it already.
              const text = EVENT_TEXT[event.kind];
              const label = text && !event.message.startsWith(text) ? text : null;
              return (
                <li key={event.id} className="event">
                  <span className="event-time">{when(event.created_at, true)}</span>
                  <span className="event-body">
                    {label && (
                      <>
                        <span className={EVENT_TONE[event.kind]}>{label}</span>
                        {": "}
                      </>
                    )}
                    {event.message}
                    <span className="muted">
                      {event.run_id !== null && ` · Vorgang ${event.run_id}`}
                      {total > 0 && ` · ${ml(total)} im Becher`}
                    </span>
                  </span>
                </li>
              );
            })}
          </ul>
        )}
      </Section>
    </div>
  );
}
