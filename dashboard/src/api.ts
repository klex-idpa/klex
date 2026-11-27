// Types and calls of the kleX web API. The shapes follow Status.to_dict() of
// the controller (docs/schnittstellen.md, section 12).

export interface Lab {
  L: number;
  a: number;
  b: number;
  hex: string;
}

export type Volumes = number[];

export interface Recipe {
  target: Lab;
  aimed_at: Lab;
  volumes_ml: Volumes;
  predicted: Lab;
  expected_delta_e: number;
  delta_e_to_target: number;
  reachable: boolean;
}

export interface RoundInfo {
  number: number;
  dosed_ml: Volumes;
  cup_ml: Volumes;
  measured: Lab | null;
  delta_e: number | null;
  outcome: string | null;
  duration_s: number;
}

export interface FaultInfo {
  source: string;
  kind: string;
  message: string;
  detail: string;
}

export interface SelftestResult {
  patch: string;
  target: Lab;
  run_id: number | null;
  end_reason: string;
  final_delta_e: number | null;
  rounds: number;
  delta_e_per_round: (number | null)[];
}

export interface PatchState {
  index: number;
  name: string;
  lab: Lab;
  state: "open" | "ok" | "saturated";
  delta_e: number | null;
}

export interface CalibrationInfo {
  kind: "pump" | "camera" | "camera_patches" | "sensor";
  can_save: boolean;
  channel: number | null;
  runs: [number, number][];
  pending_run_s: number | null;
  suggested_run_s: number | null;
  flow_ml_per_s: number | null;
  afterflow_ml: number | null;
  next_step: "dark" | "white" | "patch" | null;
  next_patch: number | null;
  next_patch_name: string | null;
  next_patch_lab: Lab | null;
  patches_measured: number[];
  patches_total: number;
  residual_delta_e: number | null;
  flat: "pending" | "done" | "skipped" | null;
  usable: number | null;
  needed: number | null;
  can_finish: boolean;
  patches: PatchState[];
  max_delta_e: number | null;
  saved: boolean;
}

export type Mode =
  | "none"
  | "mix"
  | "data_capture"
  | "selftest"
  | "calibrate_pump"
  | "calibrate_camera"
  | "calibrate_camera_patches"
  | "calibrate_sensor";

export interface Status {
  revision: number;
  state: string;
  mode: Mode;
  busy: boolean;
  stopping: boolean;
  allowed_commands: string[];
  prompt: string | null;
  prompt_text: string | null;
  message: string | null;
  round: number | null;
  max_rounds: number | null;
  target: Lab | null;
  target_source: string;
  candidates: { lab: Lab; share: number }[];
  recipe: Recipe | null;
  cup_ml: Volumes;
  cup_total_ml: number;
  last_measurement: Lab | null;
  last_delta_e: number | null;
  last_channels: number[] | null;
  history: RoundInfo[];
  run_id: number | null;
  end_reason: string | null;
  reason_text: string | null;
  fault: FaultInfo | null;
  estop_pressed: boolean;
  hardware_faults: FaultInfo[];
  calibrated: { pump: string | null; camera: string | null; sensor: string | null };
  data_capture: {
    series: string;
    cup_number: number;
    points_in_cup: number;
    points_total: number;
    room_ml: number;
    source: "plan" | "random";
    steps_left_in_cup: number | null;
  } | null;
  selftest: {
    series: string;
    patches: string[];
    next_index: number;
    results: SelftestResult[];
    finished: boolean;
  } | null;
  calibration: CalibrationInfo | null;
  camera_calibration_default: "patches" | "card";
  model: {
    name: string;
    fitted: boolean;
    training: boolean;
    trained_at: string | null;
    comparison: Comparison | null;
  } | null;
}

export interface SimState {
  assist: boolean;
  speed: number;
  estop_pressed: boolean;
  cup_ml: Volumes;
  cup_total_ml: number;
  cup_hex: string | null;
  scene: "object" | "card" | "empty" | "patch" | "overexposed";
  scene_patch: number | null;
  mishap: "flat" | "patch" | null;
  object_colours: string[];
  under_sensor: number | null;
  under_sensor_name: string | null;
  faults: Record<string, string>;
  jammed: string[];
}

export interface Info {
  version: string;
  simulated: boolean;
  channels: { index: number; name: string; label: string }[];
  limits: {
    delta_e_limit: number;
    unreachable_delta_e: number;
    max_rounds: number;
    max_volume_ml: number;
    first_mix_ml: number;
    max_total_time_s: number;
    min_sensor_patches: number;
    selftest_targets: number;
    min_data_points: number;
  };
  heartbeat_interval_s: number;
  card: {
    name: string;
    illuminant: string;
    observer: string;
    observer_matches: boolean;
    stated_for: string;
    is_list: boolean;
    rows: number;
    columns: number;
    patches: { index: number; name: string; lab: Lab }[];
  };
  commands: string[];
  end_reason_text: Record<string, string>;
  prompt_text: Record<string, string>;
}

export interface RoundRecord {
  id: number;
  run_id: number;
  number: number;
  created_at: string;
  dosed_ml: Volumes;
  cup_ml: Volumes;
  measured: Lab | null;
  delta_e: number | null;
  outcome: string | null;
}

export interface RunRecord {
  id: number;
  mode: string;
  series: string | null;
  started_at: string;
  finished_at: string | null;
  target: Lab;
  target_source: string;
  recipe_ml: Volumes | null;
  expected_delta_e: number | null;
  end_reason: string | null;
  end_reason_text: string | null;
  final_delta_e: number | null;
  rounds: RoundRecord[];
}

export interface EventRecord {
  id: number;
  created_at: string;
  kind: string;
  message: string;
  run_id: number | null;
  details: Record<string, unknown> | null;
}

export interface DataPointRecord {
  id: number;
  created_at: string;
  series: string;
  source: string;
  point: { volumes_ml: Volumes; lab: Lab; channels: number[] | null };
}

export interface CalibrationEntry {
  active_since: string | null;
  active: {
    flow_ml_per_s?: number[];
    afterflow_ml?: number[];
    n_patches?: number;
    residual_delta_e?: number;
    card?: string;
    way?: "patches" | "card";
  } | null;
  unreadable: boolean;
  history: { id: number; created_at: string; note: string }[];
  channel_dates?: (string | null)[];
}

export type Calibrations = Record<"pump" | "camera" | "sensor", CalibrationEntry>;

export interface FitReport {
  n_points: number;
  mean_delta_e: number;
  max_delta_e: number;
}

export interface Comparison {
  created_at: string;
  n_points: number;
  n_train: number;
  n_test: number;
  n_without_channels: number;
  split: string;
  variants: { name: string; train: FitReport; test: FitReport; note: string }[];
  chosen: string;
}

export interface ModelInfo {
  model: { name: string; fitted: boolean };
  report: Comparison | null;
  data_points: number;
  min_data_points: number;
}

export class ApiError extends Error {}

async function read<T>(response: Response): Promise<T> {
  if (response.ok) return (await response.json()) as T;
  let text = "Das Gerät hat die Anfrage abgelehnt.";
  try {
    const body = await response.json();
    if (typeof body.detail === "string") text = body.detail;
  } catch {
    // Not JSON: keep the general text.
  }
  throw new ApiError(text);
}

export async function get<T>(path: string): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, { headers: { Accept: "application/json" } });
  } catch {
    throw new ApiError("Keine Verbindung zum Gerät.");
  }
  return read<T>(response);
}

export async function post<T>(path: string, body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body ?? {}),
    });
  } catch {
    throw new ApiError("Keine Verbindung zum Gerät.");
  }
  return read<T>(response);
}

export function sendCommand(name: string, body?: unknown): Promise<unknown> {
  return post(`/api/commands/${name}`, body);
}
