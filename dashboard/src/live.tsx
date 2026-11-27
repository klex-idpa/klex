import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { ApiError, get, sendCommand } from "./api";
import type { Info, SimState, Status } from "./api";

interface Live {
  info: Info;
  status: Status;
  sim: SimState | null;
  clients: number;
  connected: boolean;
  /** True if the controller lists the command as allowed and the line is up. */
  can: (command: string) => boolean;
  /** Sends a command. A refusal shows as a note, it never throws. */
  run: (command: string, body?: unknown) => Promise<boolean>;
  note: string | null;
  setNote: (text: string | null) => void;
}

const Context = createContext<Live | null>(null);

export function useLive(): Live {
  const live = useContext(Context);
  if (live === null) throw new Error("no live connection");
  return live;
}

interface Message {
  type: string;
  seq: number;
  clients: number;
  status: Status;
  sim?: SimState;
}

const RETRY_MS = 1000;

export function LiveProvider({ children }: { children: ReactNode }) {
  const [info, setInfo] = useState<Info | null>(null);
  const [message, setMessage] = useState<Message | null>(null);
  const [connected, setConnected] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const socket = useRef<WebSocket | null>(null);

  useEffect(() => {
    let stopped = false;
    let retry: ReturnType<typeof setTimeout> | undefined;
    const load = () => {
      get<Info>("/api/info")
        .then((data) => !stopped && setInfo(data))
        .catch(() => {
          if (!stopped) retry = setTimeout(load, RETRY_MS);
        });
    };
    load();
    return () => {
      stopped = true;
      clearTimeout(retry);
    };
  }, []);

  useEffect(() => {
    let stopped = false;
    let retry: ReturnType<typeof setTimeout> | undefined;
    const connect = () => {
      const scheme = location.protocol === "https:" ? "wss" : "ws";
      const ws = new WebSocket(`${scheme}://${location.host}/api/ws`);
      socket.current = ws;
      ws.onopen = () => setConnected(true);
      ws.onmessage = (event) => {
        const data = JSON.parse(event.data) as Message;
        if (data.type !== "status") return;
        setMessage(data);
      };
      ws.onclose = () => {
        if (socket.current === ws) socket.current = null;
        setConnected(false);
        if (!stopped) retry = setTimeout(connect, RETRY_MS);
      };
    };
    connect();
    return () => {
      stopped = true;
      clearTimeout(retry);
      socket.current?.close();
    };
  }, []);

  const interval = info?.heartbeat_interval_s;
  useEffect(() => {
    if (interval === undefined) return;
    const beat = () => {
      const ws = socket.current;
      if (ws !== null && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: "heartbeat" }));
      }
    };
    const worker = new Worker(new URL("./beat.worker.ts", import.meta.url), { type: "module" });
    worker.onmessage = beat;
    worker.postMessage(interval * 1000);
    return () => worker.terminate();
  }, [interval]);

  const status = message?.status ?? null;
  const allowed = status?.allowed_commands;
  const can = useCallback(
    (command: string) => connected && allowed !== undefined && allowed.includes(command),
    [connected, allowed],
  );
  const run = useCallback(async (command: string, body?: unknown) => {
    try {
      await sendCommand(command, body);
      setNote(null);
      return true;
    } catch (error) {
      setNote(error instanceof ApiError ? error.message : "Der Befehl ist fehlgeschlagen.");
      return false;
    }
  }, []);

  const value = useMemo<Live | null>(
    () =>
      info === null || message === null || status === null
        ? null
        : {
            info,
            status,
            sim: message.sim ?? null,
            clients: message.clients,
            connected,
            can,
            run,
            note,
            setNote,
          },
    [info, message, status, connected, can, run, note],
  );

  if (value === null) {
    return (
      <main className="boot">
        <p className="boot-name">kleX</p>
        <p className="muted">Verbindung zum Gerät wird aufgebaut.</p>
      </main>
    );
  }
  return <Context.Provider value={value}>{children}</Context.Provider>;
}
