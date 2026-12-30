// Miroir des schémas de l'API (apps/api). À générer depuis OpenAPI quand l'API se stabilisera.
export type Role = "owner" | "admin" | "engineer" | "analyst" | "viewer";

export type Me = {
  id: string;
  email: string;
  name: string;
  active_organization_id: string | null;
  memberships: {
    organization_id: string;
    organization_name: string;
    role: Role;
  }[];
};

export type Member = {
  user_id: string;
  name: string;
  email: string;
  role: Role;
  joined_at: string;
};

export type Sector =
  "plastics" | "pharma" | "food" | "brewing" | "chemical" | "other";

export type Project = {
  id: string;
  name: string;
  sector: Sector;
  description: string;
  created_at: string;
  updated_at: string;
};

export type Variable = {
  name: string;
  symbol: string;
  unit: string;
  description: string;
  default: number;
  bounds: [number | null, number | null];
  valid_range: [number, number] | null;
  illustrative_default: boolean;
};

export type ModelCard = {
  id: string;
  version: string;
  title: string;
  sector: string;
  level: string;
  summary: string;
  equations: string[];
  assumptions: string[];
  limits: string[];
  references: string[];
  parameters: Variable[];
  states: Variable[];
  default_horizon_s: number;
  default_method: string;
  /** position : modèle stationnaire, résultats = profils le long de x et grandeurs calculées. */
  axis: "time" | "position";
  outputs: Variable[];
};

/** Origine d'une valeur : aucune valeur n'entre dans un calcul sans dire d'où elle vient. */
export type ValueSource = {
  source: "user" | "material_db" | "dataset" | "assumption" | "illustrative";
  reference: string;
};

export type Version = {
  id: string;
  number: number;
  model_id: string;
  model_version: string;
  parameters: Record<string, number>;
  initial_state: Record<string, number>;
  sources: Record<string, ValueSource>;
  spec: Record<string, unknown> | null; // étude avancée : spécification complète
  comment: string;
  created_at: string;
};

export type Study = {
  id: string;
  project_id: string;
  name: string;
  model_id: string;
  created_at: string;
  latest_version: Version;
};

// model : null pour une étude avancée (spécification complète, pas de fiche de bibliothèque).
export type StudyDetail = Study & {
  versions: Version[];
  model: ModelCard | null;
};
export type LibraryStudy = StudyDetail & { model: ModelCard };

export type SolverSettings = {
  horizon_s: number | null;
  method: string | null;
  rtol: number;
  atol: number;
  n_points: number;
};

export type Scenario = {
  id: string;
  study_version_id: string;
  name: string;
  overrides: Record<string, number>;
  initial_state: Record<string, number>;
  settings: SolverSettings;
  analysis: { kind: AnalysisKind } | null;
  created_at: string;
};

export type AnalysisKind =
  "design" | "sensitivity" | "uncertainty" | "optimization" | "convergence" | "calibration";

/** Statistique lue sur une série ; « value » pour une grandeur unique. */
export type Stat = "value" | "final" | "min" | "max" | "mean";

export type AnalysisOptions = {
  factors: { path: string; unit: string; value: number }[];
  responses: { name: string; unit: string; series: boolean }[];
  convergence: ("mesh" | "time_step")[];
  calibration: boolean;
};

type Num = number | null; // null : calcul en échec ou grandeur non définie
type LimitOf<T> = { response: number; kind: "at_most" | "at_least"; limit: number } & T;

/** Champs communs aux analyses qui enchaînent des calculs : une ligne de x et de y par calcul. */
type Sampled = {
  factors: { path: string; unit: string; value: number }[];
  responses: { name: string; stat: Stat; unit: string; base: Num }[];
  runs: number;
  failed: number;
  error: string | null;
  x: number[][];
  y: Num[][];
};

export type Surface = {
  terms: number[][];
  constant: number;
  coefficients: number[];
  r2: number;
  q2: number;
  rmse_cv: number;
};

export type DesignResult = Sampled & {
  kind: "design";
  method: "grid" | "latin_hypercube" | "central_composite";
  bounds: [number, number][];
  surfaces: (Surface | null)[];
};
export type SensitivityResult = Sampled & {
  kind: "sensitivity";
  method: "local" | "sobol";
  bounds: [number, number][];
  low?: Num[][]; // [facteur][réponse]
  high?: Num[][];
  first?: Num[][]; // [réponse][facteur]
  total?: Num[][];
};
export type UncertaintyResult = Sampled & {
  kind: "uncertainty";
  stats: {
    count: number;
    mean?: number;
    std?: number;
    p025?: number;
    p50?: number;
    p975?: number;
    rank_correlation?: Num[];
  }[];
  limits: LimitOf<{ probability: number }>[];
};
export type OptimizationResult = Sampled & {
  kind: "optimization";
  objectives: { response: number; goal: "min" | "max" }[];
  feasible: boolean;
  best: number;
  at_bound: boolean[];
  limits: LimitOf<{ active: boolean }>[];
  front: number[];
};
export type ConvergenceResult = Sampled & {
  kind: "convergence";
  variable: "mesh" | "time_step";
  levels: { factor: number; value: number }[];
  order: Num;
  expected_order: Num;
  extrapolated: Num;
  study_value: number;
  error: number;
  tolerance: number;
  verified: boolean;
};
export type CalibrationResult = {
  kind: "calibration";
  dataset: string;
  reference: string;
  success: boolean;
  points: number;
  rmse: number;
  values: {
    path: string;
    unit: string;
    start: number;
    value: number;
    std: Num;
    low: Num;
    high: Num;
  }[];
  correlation: Num[][];
  fit: {
    series: string;
    unit: string;
    time_s: number[];
    measured: Num[];
    model_time_s: number[];
    model: number[];
  }[];
};
export type AnalysisResult =
  | DesignResult
  | SensitivityResult
  | UncertaintyResult
  | OptimizationResult
  | ConvergenceResult
  | CalibrationResult;

export type RunStatus =
  "queued" | "running" | "succeeded" | "failed" | "timeout";

export type RunSummary = {
  id: string;
  scenario_id: string;
  status: RunStatus;
  queued_at: string;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
};

export type StudyRun = RunSummary & {
  scenario_name: string;
  analysis: AnalysisKind | null;
};

export type Credits = {
  granted: number;
  used: number;
  balance: number;
  reserve: { fast: number; heavy: number }; // plafond réservé au lancement
};

export type RunDetail = RunSummary & {
  credits: number; // réservés tant que le run n'est pas terminé, puis consommés
  study_id: string;
  study_name: string;
  scenario_name: string;
  model_id: string;
  model_version: string;
  inputs: {
    parameters: Record<string, number>;
    initial_state: Record<string, number>;
    settings: SolverSettings;
    spec?: Record<string, unknown>; // spécification complète, avec la source de chaque valeur
    analysis?: { kind: AnalysisKind };
  };
  sim_core_version: string | null;
  fingerprint: string | null;
  solver_report: {
    method: string;
    rtol: number;
    atol: number;
    steps: number;
    rhs_evaluations: number;
    jacobian_evaluations: number;
    message: string;
    isolation?: "network_off" | "none"; // absent des runs antérieurs à la tranche 1.6
  } | null;
  warnings: { variable: string; message: string }[];
  confidence: {
    level: "exploratory" | "unverified";
    label: string;
    reasons: string[];
  };
  result: {
    time_s?: number[]; // modèle dynamique
    position_m?: number[]; // modèle stationnaire
    outputs?: Record<string, number | null>;
    series: Record<string, number[]>;
    units: Record<string, string>;
    field_tx?: number[][]; // études avancées 1D : (temps, position)
    field?: import("@/components/FieldView").Field; // éléments finis
    analysis?: AnalysisResult;
  } | null;
  cpu_seconds: number | null;
  model: ModelCard | null;
};

export type LibraryRun = RunDetail & { model: ModelCard };

export const isLibraryStudy = (s: StudyDetail): s is LibraryStudy =>
  s.model !== null;
export const isLibraryRun = (r: RunDetail): r is LibraryRun => r.model !== null;

export type CopilotAction = {
  id: string;
  tool: string;
  input: Record<string, unknown>;
  output: Record<string, unknown> | unknown[] | null;
  status: "done" | "error" | "pending" | "confirmed" | "cancelled";
};

export type ConversationSummary = { id: string; title: string; updated_at: string };

export type Conversation = ConversationSummary & {
  messages: {
    role: "user" | "assistant";
    text: string;
    actions: CopilotAction[];
    unsourced: string[];
  }[];
};

export type MaterialCategory = "metal" | "ceramic" | "polymer" | "composite" | "liquid" | "gas" | "other";

export type MaterialSummary = {
  id: string;
  version: number;
  name: string;
  category: MaterialCategory;
  composition: string;
  own: boolean;
  properties: string[];
};

/** Variable d'une propriété (T en K, pression, masse molaire…) et son domaine de validité. */
export type MaterialAxis = {
  name: string;
  unit: string;
  low: number | null;
  high: number | null;
  default: number | null;
  label: string;
};

export type MaterialProperty = {
  key: string;
  variant: string;
  label: string;
  form: "value" | "expression" | "points";
  unit: string;
  value: number | null;
  expression: string;
  points: [number, number][];
  parameters: Record<string, string>;
  axes: MaterialAxis[];
  uncertainty: number | null;
  citation: string;
  url: string;
  note: string;
  curve: [number, number][];
  curve_unit: string;
};

/** Contenu saisi d'une fiche, avec les unités sous leur forme de calcul. */
export type MaterialSheet = {
  name: string;
  category: MaterialCategory;
  composition: string;
  description: string;
  properties: {
    key: string;
    variant: string;
    unit: string;
    value: number | null;
    expression: string;
    points: [number, number][];
    parameters: Record<string, { value: number; unit: string }>;
    variables: MaterialAxis[];
    uncertainty: number | null;
    citation: string;
    url: string;
    note: string;
  }[];
};

export type Material = MaterialSummary & {
  description: string;
  sheet: MaterialSheet;
  details: MaterialProperty[];
};

export type MaterialValue = {
  key: string;
  variant: string;
  label: string;
  value: { value?: number; unit: string; reference: string; [k: string]: unknown } | null;
  problem: string | null;
};
