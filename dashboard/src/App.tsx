import { useEffect, useState } from "react";
import { MODE_TEXT, deltaE, joinFacts, ml } from "./format";
import { useLive } from "./live";
import { CommandButton } from "./parts/basics";
import { SimPanel } from "./parts/SimPanel";
import { Betriebsarten } from "./views/Betriebsarten";
import { Kalibrierung } from "./views/Kalibrierung";
import { Mischen } from "./views/Mischen";
import { Protokoll } from "./views/Protokoll";

const VIEWS = [
  { id: "mischen", title: "Mischen", view: Mischen },
  { id: "betriebsarten", title: "Betriebsarten", view: Betriebsarten },
  { id: "kalibrierung", title: "Kalibrierung", view: Kalibrierung },
  { id: "protokoll", title: "Protokoll", view: Protokoll },
] as const;

function currentView(): string {
  const id = location.hash.replace(/^#\/?/, "");
  return VIEWS.some((v) => v.id === id) ? id : "mischen";
}

/** Emergency stop, faults and a lost connection: shown in every view. */
function Alerts() {
  const { status, connected } = useLive();
  if (!connected) {
    return (
      <div className="alert alert-bad" role="alert">
        <p className="alert-title">Keine Verbindung zum Gerät</p>
        <p>
          Das Dashboard verbindet sich von selbst neu. Ein laufender Vorgang hält nach wenigen
          Sekunden ohne Verbindung sicher an.
        </p>
      </div>
    );
  }
  if (status.estop_pressed) {
    return (
      <div className="alert alert-bad" role="alert">
        <p className="alert-title">Not-Aus betätigt</p>
        <p>
          Pumpen und Rührer sind stromlos. Ursache beheben und den Not-Aus-Taster entriegeln. Danach
          hier quittieren. Nichts läuft von selbst wieder an.
        </p>
      </div>
    );
  }
  if (status.state === "Abbruch") {
    const frozen = joinFacts([
      status.round !== null && `Durchgang ${status.round}`,
      status.cup_total_ml > 0 && `${ml(status.cup_total_ml)} im Becher`,
      status.last_delta_e !== null && `letzte Messung ${deltaE(status.last_delta_e)}`,
    ]);
    return (
      <div className="alert alert-bad" role="alert">
        <p className="alert-title">{status.reason_text ?? "Abbruch"}</p>
        <p>
          Das Gerät steht, Pumpen und Rührer sind aus.{frozen && ` Stand beim Halt: ${frozen}.`} Becher
          prüfen, dann quittieren. Erst danach nimmt das Gerät wieder Befehle an.
        </p>
        {status.fault?.detail && <p className="alert-detail">{status.fault.detail}</p>}
        <CommandButton command="acknowledge" kind="primary">
          Quittieren
        </CommandButton>
      </div>
    );
  }
  if (status.hardware_faults.length > 0) {
    return (
      <div className="alert alert-warn" role="alert">
        <p className="alert-title">
          {status.hardware_faults.length === 1 ? "Eine Komponente antwortet nicht" : "Komponenten antworten nicht"}
        </p>
        <p>
          {status.hardware_faults.map((fault) => fault.message).join(" · ")}. Abläufe, die diese
          Komponente brauchen, halten an, bevor eine Pumpe läuft.
        </p>
      </div>
    );
  }
  return null;
}

function Notes() {
  const { status, note, setNote } = useLive();
  return (
    <>
      {note !== null && (
        <div className="note note-refused" role="alert">
          <span>{note}</span>
          <button type="button" className="link" onClick={() => setNote(null)}>
            Schliessen
          </button>
        </div>
      )}
      {status.model?.training && (
        <div className="note" role="status">
          Das Mischmodell wird neu erstellt. Solange nimmt das Gerät keine Befehle an, es bewegt sich
          nichts.
        </div>
      )}
      {status.message !== null && status.state !== "Rezept" && status.mode !== "calibrate_camera_patches" && (
        <div className="note" role="status">
          {status.message}
        </div>
      )}
    </>
  );
}

export function App() {
  const { status, clients, connected, info } = useLive();
  const [view, setView] = useState(currentView);
  useEffect(() => {
    const onHash = () => setView(currentView());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const View = VIEWS.find((v) => v.id === view)?.view ?? Mischen;
  const stateTone = status.state === "Abbruch" ? "bad" : status.busy ? "attention" : undefined;

  return (
    <div className="app">
      <header className="top">
        <a className="brand" href="#/mischen">
          kleX
        </a>
        <nav className="nav" aria-label="Ansichten">
          {VIEWS.map((v) => (
            <a
              key={v.id}
              href={`#/${v.id}`}
              className={v.id === view ? "nav-item nav-item-on" : "nav-item"}
              aria-current={v.id === view ? "page" : undefined}
            >
              {v.title}
            </a>
          ))}
        </nav>
        <p className="top-state">
          <span className={stateTone}>
            {!connected ? "getrennt" : status.model?.training ? "Modell wird erstellt" : status.state}
          </span>
          {status.mode !== "none" && status.mode !== "mix" && (
            <span className="muted"> · {MODE_TEXT[status.mode]}</span>
          )}
          {clients > 1 && <span className="muted"> · {clients} Dashboards offen</span>}
          {info.simulated && <span className="muted"> · Simulator</span>}
        </p>
      </header>
      <main className="main">
        <Alerts />
        <Notes />
        <View />
      </main>
      <SimPanel />
    </div>
  );
}
