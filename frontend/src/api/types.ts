/** Shared type definitions for the type-practice API. */

export interface Segment {
  type: string;
  content?: string;
  url?: string;
  position?: number;
  startTimeMs?: number;
  endTimeMs?: number;
  /** anki-search segments only (fields of the note drawn this session): */
  caption?: string;
  pinyinMap?: Record<string, string>;
  noteId?: number;
  fingerprint?: string;
}

/** Per-note-type field config of an anki-search material. */
export interface AnkiFieldConfigItem {
  typingField: string;
  captionField?: string | null;
}

export interface Material {
  id: string;
  title: string;
  tags: string[];
  content: string;
  segments: Segment[];
  videoUrl?: string;
  /**
   * anki-search materials only (ADR 0004): their payload carries no
   * ``content``/``segments`` — the play path synthesizes them from the
   * session endpoint. Guard with a truthiness check before using them.
   */
  source?: "anki-search";
  fieldConfig?: Record<string, AnkiFieldConfigItem>;
  /** anki-search materials only: false = hidden from the child library (AK-07). */
  visible?: boolean;
  /** anki-search materials only: the stored query + per-session draw cap. */
  query?: string;
  drawCount?: number;
}

export interface TopicOptions {
  language: string;
  lengthAuto: boolean;
  lengthMin?: number;
  lengthMax?: number;
}

export interface LlmConfig {
  baseUrl: string;
  apiKey: string;
  model: string;
}

export interface AnkiConfig {
  username: string;
  password: string;
}

/** Sentinel returned by GET /api/config instead of the stored AnkiWeb password. */
export const MASKED_PASSWORD = "__MASKED__";

export interface AppConfig {
  skipPunctuation: boolean;
  skipLimit: number;
  typingMode: "typing" | "pinyin";
  llm: LlmConfig;
  anki: AnkiConfig;
}

export interface SegmentResult {
  index: number;
  accuracy: number;
  timeMs: number;
  correctChars: number;
}

export interface Progress {
  materialId: string;
  currentSegmentIndex: number;
  completedSegments: number[];
  segmentResults: SegmentResult[];
  isComplete: boolean;
}

export interface ExportRequest {
  mode: "all" | "tags" | "ids";
  tags?: string[];
  ids?: string[];
}

export interface ExportData {
  version: number;
  exportedAt: string;
  materials: { id: string; title: string; tags: string[]; content: string }[];
}

export interface ImportConflict {
  index: number;
  imported: { id: string; title: string; tags: string[]; content: string };
  local: { id: string; title: string; tags: string[]; content: string };
}

export interface ImportNewItem {
  index: number;
  material: { id: string; title: string; tags: string[]; content: string };
}

export interface ImportDetectResult {
  upload_id: string;
  total: number;
  conflicts: ImportConflict[];
  new: ImportNewItem[];
}

export interface ImportResolveResult {
  imported: number;
  skipped: number;
  updated: number;
  total: number;
}
