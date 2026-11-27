import type { CalibrationInfo, PatchState } from "../api";
import { deltaE } from "../format";
import { useLive } from "../live";
import { CommandButton, Facts, Section } from "../parts/basics";

const FLAT_TEXT: Record<string, string> = {
  pending: "Weissbild offen",
  done: "Weissbild aufgenommen",
  skipped: "ohne Weissbild",
};

function PatchRow({ patch, next, finished }: { patch: PatchState; next: boolean; finished: boolean }) {
  const { can, run, status } = useLive();
  const captured = patch.state !== "open";
  const ready = can("capture_patch");
  return (
    <li className={next ? "fan-row fan-row-next" : "fan-row"}>
      <span className="fan-colour" style={{ background: patch.lab.hex }} aria-hidden="true" />
      <span className="fan-name">
        {patch.name}
        <span className="fan-state">
          {patch.state === "open" && <span className="muted">{next ? "als Nächstes" : "offen"}</span>}
          {patch.state === "ok" && (
            <span>
              aufgenommen
              {patch.delta_e !== null && <span className="muted"> · {deltaE(patch.delta_e)}</span>}
              {patch.delta_e === null && finished && <span className="muted"> · neu, noch nicht eingerechnet</span>}
            </span>
          )}
          {patch.state === "saturated" && <span className="attention">überbelichtet, zählt nicht</span>}
        </span>
      </span>
      <span className="fan-actions">
        <button
          type="button"
          className="link"
          disabled={!ready || status.busy}
          onClick={() => run("capture_patch", { patch: patch.index })}
          aria-label={`Feld ${patch.name} ${captured ? "erneut aufnehmen" : "aufnehmen"}`}
        >
          {captured ? "Wiederholen" : "Aufnehmen"}
        </button>
        {captured && (
          <button
            type="button"
            className="link"
            disabled={!can("remove_patch")}
            onClick={() => run("remove_patch", { patch: patch.index })}
            aria-label={`Feld ${patch.name} entfernen`}
          >
            Entfernen
          </button>
        )}
      </span>
    </li>
  );
}

/** Guided camera calibration from the single strips of a colour fan (F11, F53). */
export function Einzelfelder({ session }: { session: CalibrationInfo }) {
  const { status, info } = useLive();
  const flat = session.flat ?? "pending";
  const usable = session.usable ?? 0;
  const needed = session.needed ?? 0;
  const captured = session.patches_measured.length;
  const finished = session.residual_delta_e !== null;
  const worst = finished
    ? session.patches.reduce<PatchState | null>(
        (max, p) => (p.delta_e !== null && (max === null || p.delta_e > (max.delta_e ?? 0)) ? p : max),
        null,
      )
    : null;

  return (
    <Section
      title="Kamera"
      facts={
        <Facts
          items={[
            "Kalibrierung mit Farbfächer läuft",
            <span className={usable >= needed ? undefined : "attention"}>
              {usable} von {needed} nötigen Feldern brauchbar
            </span>,
            `${captured} von ${session.patches_total} aufgenommen`,
            FLAT_TEXT[flat],
            status.busy && <span className="attention">{status.state}</span>,
          ]}
        />
      }
    >
      <div className="fan-now">
        {flat === "pending" ? (
          <>
            <p className="fan-step">Schritt 1: Weissbild der leeren Fotobox</p>
            <p className="text">
              Fotobox leeren und die Tür schliessen. Das Weissbild gleicht aus, dass das Bild zum Rand
              hin dunkler wird. Empfohlen, später jederzeit wiederholbar.
            </p>
            <div className="actions">
              <CommandButton command="capture_flat_frame" kind="primary" className="button button-primary button-large">
                Weissbild aufnehmen
              </CommandButton>
              <CommandButton command="skip_flat_frame">Ohne Weissbild weiter</CommandButton>
            </div>
          </>
        ) : session.next_patch === null ? (
          <>
            <p className="fan-step">Alle Felder sind aufgenommen</p>
            <p className="text">
              Einzelne Felder lassen sich in der Liste wiederholen oder entfernen. Danach die
              Kalibrierung berechnen.
            </p>
          </>
        ) : (
          <>
            <p className="fan-step">
              <span
                className="fan-next-colour"
                style={{ background: session.next_patch_lab?.hex }}
                aria-hidden="true"
              />
              <span>
                Feld «{session.next_patch_name}» einlegen
                <span className="fan-step-note">
                  Den Streifen an den Messort in der Fotobox legen, er muss ihn ganz bedecken. Tür
                  schliessen.
                </span>
              </span>
            </p>
            <div className="actions">
              <CommandButton command="capture_patch" kind="primary" className="button button-primary button-large">
                Feld «{session.next_patch_name}» aufnehmen
              </CommandButton>
            </div>
          </>
        )}
        {status.message !== null && (
          <p className={session.saved ? "hint hint-good" : "hint"} role="status">
            {status.message}
          </p>
        )}
      </div>

      {finished && (
        <div className="fan-result">
          <p className="fan-result-title">
            {session.saved ? (
              <span className="good">Gespeichert und in Betrieb</span>
            ) : (
              <span className="attention">Geändert seit dem letzten Speichern</span>
            )}
          </p>
          <Facts
            items={[
              `mittlere Restabweichung ${deltaE(session.residual_delta_e)}`,
              `grösste ${deltaE(session.max_delta_e)}${worst ? ` (Feld ${worst.name})` : ""}`,
              `${usable} Felder eingerechnet`,
            ]}
          />
        </div>
      )}
      {!finished && captured > 0 && (
        <p className="facts">
          Noch nichts gespeichert · die Restabweichung je Feld erscheint nach dem Berechnen
        </p>
      )}

      <div className="actions">
        <CommandButton command="finish_patch_calibration" kind={session.saved ? "plain" : "primary"}>
          {finished || session.saved ? "Neu berechnen und speichern" : "Kalibrierung berechnen und speichern"}
        </CommandButton>
        {flat !== "pending" && (
          <CommandButton command="capture_flat_frame">
            {flat === "done" ? "Weissbild wiederholen" : "Weissbild nachholen"}
          </CommandButton>
        )}
        <CommandButton command="end_session">
          {session.saved ? "Kalibrierung abschliessen" : "Beenden ohne Speichern"}
        </CommandButton>
      </div>
      {!session.can_finish && flat !== "pending" && (
        <p className="facts">
          Berechnen ist möglich ab {needed} brauchbaren Feldern · je mehr Felder, über den Farbraum
          verteilt, desto besser
        </p>
      )}

      <ol className="fan" aria-label="Felder der Referenz">
        {session.patches.map((patch) => (
          <PatchRow
            key={patch.index}
            patch={patch}
            next={flat !== "pending" && session.next_patch === patch.index}
            finished={finished}
          />
        ))}
      </ol>
      {!info.card.observer_matches && (
        <p className="facts">
          Die Referenz gibt ihre Werte für {info.card.stated_for} an · das Gerät rechnet mit dem
          2-Grad-Beobachter, die Restabweichung enthält diesen Unterschied
        </p>
      )}
      <p className="facts">
        Farbfeld: Sollwert der Referenz · «Aufnehmen» und «Wiederholen» gelten für das Feld, das gerade
        in der Fotobox liegt
      </p>
    </Section>
  );
}
