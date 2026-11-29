/** Shared type definitions for the type-practice API. */

export interface Segment {
  type: string;
  content?: string;
  url?: string;
  position?: number;
  startTimeMs?: number;
  endTimeMs?: number;
  /** Anki-imported segments only: */
  caption?: string;
  pinyinMap?: Record<string, string>;
  noteId?: number;
  fingerprint?: string;
}

/** Per-note-type field config of an Anki-imported material. */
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
   * Anki-imported materials only. ``content`` is absent in the actual
   * payload (content lives in segments) — guard with a truthiness check
   * before using it. ``anki-search`` = dynamic search material (ADR 0004):
   * its list payload also carries no segments/content — the play path
   * synthesizes them from the session endpoint.
   */
  source?: "anki" | "anki-search";
  deckId?: number;
  fieldConfig?: Record<string, AnkiFieldConfigItem>;
  /** Anki materials only: false = hidden from the child library (AK-07). */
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
