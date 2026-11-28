/** Anki sync API — protected endpoints, always send authHeader. */
import { authHeader } from "./auth";

const API_BASE = "/api";

export type SyncState = "idle" | "syncing" | "success" | "error";

export interface AnkiSyncStatus {
  state: SyncState;
  error: string | null;
}

export interface AnkiDeck {
  name: string;
  cardCount: number;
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
