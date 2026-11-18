import { atlasFetch } from "./client";

export type Note = {
  id: string;
  instrument_id: string;
  symbol: string;
  body: string;
  created_at: string;
  updated_at: string;
};

export type NotesListResponse = {
  items: Note[];
};

/** List private notes for an instrument (authenticated session user only). */
export function fetchInstrumentNotes(
  idOrSymbol: string,
): Promise<NotesListResponse> {
  const encoded = encodeURIComponent(idOrSymbol);
  return atlasFetch<NotesListResponse>(
    `/api/v1/instruments/${encoded}/notes`,
    {
      method: "GET",
      cache: "no-store",
    },
  );
}

/** Create a private note on a supported instrument. */
export function createInstrumentNote(
  idOrSymbol: string,
  body: string,
): Promise<Note> {
  const encoded = encodeURIComponent(idOrSymbol);
  return atlasFetch<Note>(`/api/v1/instruments/${encoded}/notes`, {
    method: "POST",
    body: { body },
    cache: "no-store",
  });
}

/** Update an owned note's body. */
export function updateNote(noteId: string, body: string): Promise<Note> {
  const encoded = encodeURIComponent(noteId);
  return atlasFetch<Note>(`/api/v1/notes/${encoded}`, {
    method: "PATCH",
    body: { body },
    cache: "no-store",
  });
}

/** Delete an owned note. */
export function deleteNote(noteId: string): Promise<void> {
  const encoded = encodeURIComponent(noteId);
  return atlasFetch<void>(`/api/v1/notes/${encoded}`, {
    method: "DELETE",
    cache: "no-store",
  });
}
