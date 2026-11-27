
const decimal = (digits: number) =>
  new Intl.NumberFormat("de-CH", { minimumFractionDigits: digits, maximumFractionDigits: digits });

const formats = [decimal(0), decimal(1), decimal(2), decimal(3)];

export function num(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "–";
  return formats[digits].format(value);
}

export function ml(value: number | null | undefined, digits = 1): string {
  return `${num(value, digits)} ml`;
}

export function deltaE(value: number | null | undefined): string {
  return value === null || value === undefined ? "Delta E –" : `Delta E ${num(value, 1)}`;
}

const dateTime = new Intl.DateTimeFormat("de-CH", {
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

const dateTimeSeconds = new Intl.DateTimeFormat("de-CH", {
  day: "2-digit",
  month: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

export function when(iso: string | null | undefined, seconds = false): string {
  if (!iso) return "–";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "–";
  return (seconds ? dateTimeSeconds : dateTime).format(date);
}

const dayOnly = new Intl.DateTimeFormat("de-CH", { day: "2-digit", month: "2-digit", year: "numeric" });

export function day(iso: string | null | undefined): string {
  if (!iso) return "–";
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? "–" : dayOnly.format(date);
}


/** Black or white, whichever reads better on the colour. */
export function inkOn(hex: string): string {
  const n = parseInt(hex.slice(1), 16);
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  return 0.299 * r + 0.587 * g + 0.114 * b > 150 ? "#17181a" : "#ffffff";
}

export function joinFacts(parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(" · ");
}

export const SOURCE_TEXT: Record<string, string> = {
  camera: "aus der Fotobox",
  hex: "Eingabe Hex",
  rgb: "Eingabe RGB",
  lab: "Eingabe CIELAB",
};

export function sourceText(source: string): string {
  if (source.startsWith("card:")) return `Referenzkarte, Feld ${source.slice(5)}`;
  return SOURCE_TEXT[source] ?? source;
}

export const MODE_TEXT: Record<string, string> = {
  none: "",
  mix: "Mischbetrieb",
  data_capture: "Datenerfassung",
  selftest: "Selbsttest",
  calibrate_pump: "Pumpenkalibrierung",
  calibrate_camera: "Kamerakalibrierung",
  calibrate_camera_patches: "Kamerakalibrierung mit Farbfächer",
  calibrate_sensor: "Sensorkalibrierung",
};

export const MODEL_TEXT: Record<string, string> = {
  absorption: "Lineares Absorptionsmodell",
  "neural-net": "Neuronales Netz",
};

/** Screen colours of the five liquids, by channel name. */
export const LIQUID_HEX: Record<string, string> = {
  cyan: "#1a9fd0",
  magenta: "#d0277f",
  yellow: "#efd21a",
  black: "#26272b",
  water: "#bcd3dc",
  white: "#fbfbf8",
};
