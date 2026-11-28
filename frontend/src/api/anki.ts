/** Anki sync API — protected endpoints, always send authHeader. */
import { authHeader } from "./auth";
import type {
  AnkiFieldConfigItem,
  Material,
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
