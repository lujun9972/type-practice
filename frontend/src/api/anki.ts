/** Anki sync API — protected endpoints, always send authHeader. */
import { authHeader } from "./auth";
import type {
  AnkiFieldConfigItem,
  Material,
  Segment,
} from "./types";

const API_BASE = "/api";

export type SyncState = "idle" | "syncing" | "success" | "error";

export interface AnkiSyncStatus {
  state: SyncState;
  error: string | null;
}

export interface AnkiDeck {
  deckId: number;
  name: string;
  cardCount: number;
}

export interface AnkiImportPreviewModel {
  modelName: string;
  fieldNames: string[];
  suggestedTypingField: string | null;
  suggestedCaptionField: string | null;
}

export interface AnkiImportPreview {
  models: AnkiImportPreviewModel[];
}

export async function triggerAnkiSync(): Promise<void> {
  const res = await fetch(`${API_BASE}/anki/sync`, {
    method: "POST",
    headers: authHeader(),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Sync failed (${res.status})`);
  }
}

export async function getAnkiSyncStatus(): Promise<AnkiSyncStatus> {
  const res = await fetch(`${API_BASE}/anki/sync/status`, {
    headers: authHeader(),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Status failed (${res.status})`);
  }
  return res.json();
}

export async function getAnkiDecks(): Promise<AnkiDeck[]> {
  const res = await fetch(`${API_BASE}/anki/decks`, {
    headers: authHeader(),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Decks failed (${res.status})`);
  }
  return res.json();
}

export async function getImportPreview(deckName: string): Promise<AnkiImportPreview> {
  const res = await fetch(
    `${API_BASE}/anki/decks/import-preview?deck=${encodeURIComponent(deckName)}`,
    { headers: authHeader() },
  );
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Import preview failed (${res.status})`);
  }
  return res.json();
}

export async function importDeck(
  deckName: string,
  fieldConfig: Record<string, AnkiFieldConfigItem>,
): Promise<Material> {
  const res = await fetch(`${API_BASE}/anki/decks/import`, {
    method: "POST",
    headers: { ...authHeader(), "Content-Type": "application/json" },
    body: JSON.stringify({ deckName, fieldConfig }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Import failed (${res.status})`);
  }
  return res.json();
}

export interface AnkiResyncSummary {
  updated: string[];
  added: number;
  changed: number;
  removed: number;
  skipped: string[];
}

/** Minimal-diff re-sync of all imported decks (AK-06). */
export async function resyncAnki(): Promise<AnkiResyncSummary> {
  const res = await fetch(`${API_BASE}/anki/resync`, {
    method: "POST",
    headers: authHeader(),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Resync failed (${res.status})`);
  }
  return res.json();
}

/** Show/hide an imported deck's material (AK-07). Returns the material. */
export async function selectAnkiDeck(
  deckName: string,
  selected: boolean,
): Promise<Material> {
  const res = await fetch(`${API_BASE}/anki/decks/select`, {
    method: "POST",
    headers: { ...authHeader(), "Content-Type": "application/json" },
    body: JSON.stringify({ deckName, selected }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Select failed (${res.status})`);
  }
  return res.json();
}

// ── Search materials (ADR 0004) ──

/** One sample card of a preview: model name + cleaned field texts. */
export interface AnkiSearchSample {
  modelName: string;
  fields: Record<string, string>;
}

/** Per-model heuristic pre-fill, same shape as AK-05's import preview. */
export interface AnkiSearchSuggestion {
  modelName: string;
  fieldNames: string[];
  suggestedTypingField: string | null;
  suggestedCaptionField: string | null;
}

export interface AnkiSearchPreview {
  /** NOTE count (find_notes), not card count — UI wording must match. */
  matchCount: number;
  /** Exactly 3 samples (may be fewer/empty at 0 matches). */
  samples: AnkiSearchSample[];
  suggestedFieldConfig: AnkiSearchSuggestion[];
}

/** A saved search material as returned by the backend. */
export interface AnkiSearchMaterial {
  id: string;
  title: string;
  query: string;
  visible?: boolean;
  drawCount?: number;
  fieldConfig?: Record<string, AnkiFieldConfigItem>;
  source: "anki-search";
  tags: string[];
}

/** POST body; PUT sends the same minus ``query`` plus ``visible``. */
export interface AnkiSearchMaterialPayload {
  query?: string;
  title?: string;
  drawCount?: number;
  fieldConfig?: Record<string, AnkiFieldConfigItem>;
  visible?: boolean;
}

/** Live preview of a query: match count + 3 samples + heuristic pre-fill. */
export async function getAnkiSearchPreview(
  query: string,
): Promise<AnkiSearchPreview> {
  const res = await fetch(
    `${API_BASE}/anki/search-materials/preview?query=${encodeURIComponent(query)}`,
    { headers: authHeader() },
  );
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Preview failed (${res.status})`);
  }
  return res.json();
}

/** Create a search material; the backend upserts on the same query. */
export async function saveAnkiSearchMaterial(
  payload: AnkiSearchMaterialPayload,
): Promise<AnkiSearchMaterial> {
  const res = await fetch(`${API_BASE}/anki/search-materials`, {
    method: "POST",
    headers: { ...authHeader(), "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Save failed (${res.status})`);
  }
  return res.json();
}

/** Partial update of one search material (title/drawCount/fieldConfig/visible). */
export async function updateAnkiSearchMaterial(
  materialId: string,
  payload: AnkiSearchMaterialPayload,
): Promise<AnkiSearchMaterial> {
  const res = await fetch(
    `${API_BASE}/anki/search-materials/${encodeURIComponent(materialId)}`,
    {
      method: "PUT",
      headers: { ...authHeader(), "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Update failed (${res.status})`);
  }
  return res.json();
}

/** Delete a search material (204). */
export async function deleteAnkiSearchMaterial(materialId: string): Promise<void> {
  const res = await fetch(
    `${API_BASE}/anki/search-materials/${encodeURIComponent(materialId)}`,
    { method: "DELETE", headers: authHeader() },
  );
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Delete failed (${res.status})`);
  }
}

/** One play session of a dynamic material (segments evaluated live). */
export interface AnkiSearchSession {
  materialId: string;
  title: string;
  /** Empty = no hits / no typing content — the child UI renders the empty state. */
  segments: Segment[];
}

/** Per-segment payload of the award call (subset of the client's SegmentResult). */
export interface AnkiAwardSegmentResult {
  correctChars: number;
  timeMs: number;
}

/** Authoritative payout for one finished dynamic session. */
export interface AnkiSearchAwardResult {
  xpAwarded: number;
  timeSeconds: number;
}

/** Open a dynamic material: re-run the query, draw and convert live. */
export async function getAnkiSearchSession(
  materialId: string,
): Promise<AnkiSearchSession> {
  const res = await fetch(
    `${API_BASE}/anki/search-materials/${encodeURIComponent(materialId)}/session`,
    { headers: authHeader() },
  );
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `打开失败 (${res.status})`);
  }
  return res.json();
}

/** Award XP + time for one finished dynamic session (full results, no dedup). */
export async function awardAnkiSearchSession(
  materialId: string,
  segmentResults: AnkiAwardSegmentResult[],
): Promise<AnkiSearchAwardResult> {
  const res = await fetch(
    `${API_BASE}/anki/search-materials/${encodeURIComponent(materialId)}/award`,
    {
      method: "POST",
      headers: { ...authHeader(), "Content-Type": "application/json" },
      body: JSON.stringify({ segmentResults }),
    },
  );
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Award failed (${res.status})`);
  }
  return res.json();
}
