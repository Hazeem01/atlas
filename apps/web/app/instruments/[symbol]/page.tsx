"use client";

import { useCallback, useEffect, useRef, useState, useTransition } from "react";
import { useParams, useRouter } from "next/navigation";

import { AppShell } from "@/components/AppShell";
import { PriceHistoryChart } from "@/components/PriceHistoryChart";
import {
  AtlasApiError,
  addToWatchlist,
  createInstrumentNote,
  deleteNote,
  fetchArtifactEvidence,
  fetchHistory,
  fetchInstrument,
  fetchInstrumentNotes,
  fetchResearchLenses,
  fetchWatchlist,
  generateResearch,
  removeFromWatchlist,
  updateNote,
  type ArtifactEvidenceResponse,
  type HistoryResponse,
  type InstrumentDetail,
  type Note,
  type ResearchHorizon,
  type ResearchLens,
} from "@/lib/api";
import {
  redirectIfUnauthorized,
  useRequireAuth,
} from "@/lib/auth/useRequireAuth";
import {
  instrumentErrorHeadline,
  instrumentErrorSupport,
  type ApiErrorLike,
} from "@/lib/errors/display";
import {
  cadenceLabel,
  formatAsOf,
  formatUsdPrice,
  freshnessSummary,
  instrumentTypeLabel,
  isMissingQuote,
  nonProductionDataNotice,
  quoteAvailabilityLabel,
} from "@/lib/instruments/display";
import {
  MAX_NOTE_BODY_LENGTH,
  NOTES_DELETE_CONFIRM,
  NOTES_EMPTY_HEADLINE,
  NOTES_EMPTY_SUPPORT,
  NOTES_SECTION_INTRO,
  NOTES_SECTION_TITLE,
  formatNoteTimestamp,
  isBlankNoteBody,
  isNoteBodyTooLong,
} from "@/lib/notes/helpers";
import {
  RESEARCH_FRAMING,
  RESEARCH_HORIZONS,
  lensStatusLabel,
  uiCopyContainsProhibitedLanguage,
} from "@/lib/research/display";
import { isOnWatchlist } from "@/lib/watchlist/helpers";
import styles from "../instruments.module.css";

const HISTORY_LOOKBACK_DAYS = 90;
const RESEARCH_POLL_MS = 2000;

/**
 * Instrument detail — profile, quote, history chart, research lenses, private notes.
 * No recommendations, predictions, target prices, or Decision UI.
 * Notes are private user records — never AI analysis or Evidence.
 */
export default function InstrumentDetailPage() {
  const params = useParams<{ symbol: string }>();
  const router = useRouter();
  const auth = useRequireAuth();
  const symbol = decodeURIComponent(params.symbol ?? "");

  const [detail, setDetail] = useState<InstrumentDetail | null>(null);
  const [history, setHistory] = useState<HistoryResponse | null>(null);
  const [lenses, setLenses] = useState<ResearchLens[]>([]);
  const [notes, setNotes] = useState<Note[]>([]);
  const [watched, setWatched] = useState(false);
  const [error, setError] = useState<ApiErrorLike | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [researchError, setResearchError] = useState<string | null>(null);
  const [notesError, setNotesError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();
  const [researchPending, startResearchTransition] = useTransition();
  const [notesPending, startNotesTransition] = useTransition();
  const [provenance, setProvenance] = useState<ArtifactEvidenceResponse | null>(
    null,
  );
  const [openProvenanceHorizon, setOpenProvenanceHorizon] = useState<
    ResearchHorizon | null
  >(null);
  const [draftBody, setDraftBody] = useState("");
  const [composerOpen, setComposerOpen] = useState(false);
  const [editingNoteId, setEditingNoteId] = useState<string | null>(null);
  const [editBody, setEditBody] = useState("");
  const [notesActivity, setNotesActivity] = useState<string | null>(null);
  const notesActivityRef = useRef<HTMLParagraphElement | null>(null);

  useEffect(() => {
    if (notesActivity) {
      notesActivityRef.current?.focus();
    }
  }, [notesActivity]);

  const loadResearch = useCallback(async (sym: string) => {
    const response = await fetchResearchLenses(sym);
    setLenses(response.lenses);
    return response.lenses;
  }, []);

  const loadNotes = useCallback(async (sym: string) => {
    const response = await fetchInstrumentNotes(sym);
    setNotes(response.items);
  }, []);

  useEffect(() => {
    if (auth.status !== "authenticated") return;
    let cancelled = false;
    void (async () => {
      try {
        const instrument = await fetchInstrument(symbol);
        if (cancelled) return;
        setDetail(instrument);
        setError(null);

        try {
          const watchlist = await fetchWatchlist();
          if (!cancelled) {
            setWatched(
              isOnWatchlist(watchlist.items, {
                symbol: instrument.symbol,
                id: instrument.id,
              }),
            );
          }
        } catch {
          // Membership is secondary; detail can still render.
        }

        try {
          await loadResearch(instrument.symbol);
        } catch {
          if (!cancelled) setLenses([]);
        }

        try {
          await loadNotes(instrument.symbol);
        } catch {
          if (!cancelled) setNotes([]);
        }

        const to = new Date();
        const from = new Date(to);
        from.setUTCDate(from.getUTCDate() - HISTORY_LOOKBACK_DAYS);
        try {
          const hist = await fetchHistory(
            symbol,
            from.toISOString().slice(0, 10),
            to.toISOString().slice(0, 10),
          );
          if (!cancelled) setHistory(hist);
        } catch (histErr) {
          if (
            histErr instanceof AtlasApiError &&
            histErr.code === "NO_DATA"
          ) {
            if (!cancelled) setHistory(null);
          }
        }
      } catch (err) {
        if (cancelled) return;
        setDetail(null);
        if (redirectIfUnauthorized(err, router)) return;
        if (err instanceof AtlasApiError) {
          setError({
            status: err.status,
            code: err.code,
            message: err.message,
          });
        } else {
          setError({ message: "Unable to load instrument." });
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [auth.status, loadNotes, loadResearch, router, symbol]);

  useEffect(() => {
    if (auth.status !== "authenticated" || !detail) return;
    const hasPending = lenses.some((lens) => lens.status === "PENDING");
    if (!hasPending) return;

    const timer = window.setInterval(() => {
      void loadResearch(detail.symbol).catch(() => {
        // Keep prior lenses on poll failure.
      });
    }, RESEARCH_POLL_MS);

    return () => {
      window.clearInterval(timer);
    };
  }, [auth.status, detail, lenses, loadResearch]);

  function onToggleWatchlist() {
    if (!detail) return;
    setActionError(null);
    startTransition(async () => {
      try {
        if (watched) {
          await removeFromWatchlist(detail.symbol);
          setWatched(false);
        } else {
          await addToWatchlist({ symbol: detail.symbol });
          setWatched(true);
        }
      } catch (err) {
        if (redirectIfUnauthorized(err, router)) return;
        if (err instanceof AtlasApiError) {
          if (err.code === "ALREADY_ON_WATCHLIST") {
            setWatched(true);
            return;
          }
          setActionError(err.message);
        } else {
          setActionError("Unable to update watchlist.");
        }
      }
    });
  }

  function onRequestResearch(horizon: ResearchHorizon) {
    if (!detail) return;
    setResearchError(null);
    startResearchTransition(async () => {
      try {
        await generateResearch(detail.symbol, horizon);
        await loadResearch(detail.symbol);
      } catch (err) {
        if (redirectIfUnauthorized(err, router)) return;
        if (err instanceof AtlasApiError) {
          setResearchError(err.message);
          try {
            await loadResearch(detail.symbol);
          } catch {
            // keep prior lenses
          }
        } else {
          setResearchError("Unable to request research.");
        }
      }
    });
  }

  function onToggleProvenance(lens: ResearchLens) {
    if (!lens.artifact_id || lens.status !== "READY") return;
    if (!lens.evidence_ids.length) return;
    const horizon = lens.horizon;
    if (openProvenanceHorizon === horizon && provenance) {
      setOpenProvenanceHorizon(null);
      setProvenance(null);
      return;
    }
    setResearchError(null);
    startResearchTransition(async () => {
      try {
        const data = await fetchArtifactEvidence(lens.artifact_id!);
        if (data.evidence.length === 0) {
          setProvenance(null);
          setOpenProvenanceHorizon(null);
          setResearchError(
            "Provenance refused: this artifact has no linked evidence.",
          );
          return;
        }
        setProvenance(data);
        setOpenProvenanceHorizon(horizon);
      } catch (err) {
        if (redirectIfUnauthorized(err, router)) return;
        if (err instanceof AtlasApiError) {
          setResearchError(err.message);
        } else {
          setResearchError("Unable to load provenance.");
        }
      }
    });
  }

  function onCreateNote() {
    if (!detail) return;
    if (isBlankNoteBody(draftBody)) {
      setNotesError("Note body must not be empty.");
      return;
    }
    if (isNoteBodyTooLong(draftBody)) {
      setNotesError(
        `Note body exceeds the maximum of ${MAX_NOTE_BODY_LENGTH} characters.`,
      );
      return;
    }
    setNotesError(null);
    startNotesTransition(async () => {
      try {
        await createInstrumentNote(detail.symbol, draftBody);
        setDraftBody("");
        setComposerOpen(false);
        await loadNotes(detail.symbol);
      } catch (err) {
        if (redirectIfUnauthorized(err, router)) return;
        if (err instanceof AtlasApiError) {
          setNotesError(err.message);
        } else {
          setNotesError("Unable to save note.");
        }
      }
    });
  }

  function onStartEdit(note: Note) {
    setEditingNoteId(note.id);
    setEditBody(note.body);
    setNotesError(null);
  }

  function onCancelEdit() {
    setEditingNoteId(null);
    setEditBody("");
  }

  function onSaveEdit() {
    if (!detail || !editingNoteId) return;
    if (isBlankNoteBody(editBody)) {
      setNotesError("Note body must not be empty.");
      return;
    }
    if (isNoteBodyTooLong(editBody)) {
      setNotesError(
        `Note body exceeds the maximum of ${MAX_NOTE_BODY_LENGTH} characters.`,
      );
      return;
    }
    setNotesError(null);
    startNotesTransition(async () => {
      try {
        await updateNote(editingNoteId, editBody);
        setEditingNoteId(null);
        setEditBody("");
        await loadNotes(detail.symbol);
      } catch (err) {
        if (redirectIfUnauthorized(err, router)) return;
        if (err instanceof AtlasApiError) {
          setNotesError(err.message);
        } else {
          setNotesError("Unable to update note.");
        }
      }
    });
  }

  function onDeleteNote(noteId: string) {
    if (!detail) return;
    if (
      typeof window !== "undefined" &&
      !window.confirm(NOTES_DELETE_CONFIRM)
    ) {
      return;
    }
    setNotesError(null);
    setNotesActivity(null);
    startNotesTransition(async () => {
      try {
        await deleteNote(noteId);
        if (editingNoteId === noteId) {
          setEditingNoteId(null);
          setEditBody("");
        }
        await loadNotes(detail.symbol);
        // The focused Delete button unmounts with its note; move focus.
        setNotesActivity("Note deleted.");
      } catch (err) {
        if (redirectIfUnauthorized(err, router)) return;
        if (err instanceof AtlasApiError) {
          setNotesError(err.message);
        } else {
          setNotesError("Unable to delete note.");
        }
      }
    });
  }

  function lensFor(horizon: ResearchHorizon): ResearchLens | undefined {
    return lenses.find((item) => item.horizon === horizon);
  }

  /**
   * Why a READY lens is still withheld, or null when it is safe to render.
   * The API already rejects directive language before an artifact reaches
   * READY; this is the last-line UI guard required by AC-4.
   */
  function readyResearchWithheldReason(
    lens: ResearchLens | undefined,
  ): "NO_EVIDENCE" | "PROHIBITED_LANGUAGE" | null {
    if (lens?.status !== "READY") {
      return null;
    }
    if (!lens.body || lens.evidence_ids.length === 0) {
      return "NO_EVIDENCE";
    }
    if (uiCopyContainsProhibitedLanguage(lens.body)) {
      return "PROHIBITED_LANGUAGE";
    }
    return null;
  }

  function canShowReadyResearch(lens: ResearchLens | undefined): boolean {
    return lens?.status === "READY" && readyResearchWithheldReason(lens) === null;
  }

  if (auth.status === "loading") {
    return (
      <AppShell showNav>
        <p className={styles.note} role="status">
          Checking session…
        </p>
      </AppShell>
    );
  }

  return (
    <AppShell user={auth.user}>
      {error ? (
        <>
          <h1 className={styles.headline}>{symbol || "Instrument"}</h1>
          <p className={styles.error} role="alert">
            {instrumentErrorHeadline(error)}
          </p>
          <p className={styles.note}>{instrumentErrorSupport(error)}</p>
        </>
      ) : null}

      {!error && !detail ? (
        <p className={styles.note} role="status">
          Loading instrument…
        </p>
      ) : null}

      {detail ? (
        <>
          <h1 className={styles.headline}>
            {detail.symbol}{" "}
            <span className={styles.type}>
              {instrumentTypeLabel(detail.instrument_type)}
            </span>
          </h1>
          <p className={styles.support}>{detail.name}</p>

          <nav className={styles.sectionNav} aria-label="On this page">
            <a href="#market-data">Market data</a>
            <a href="#research">Research</a>
            <a href="#notes">Notes</a>
          </nav>

          <p className={styles.note}>
            <button
              type="button"
              className={styles.button}
              onClick={onToggleWatchlist}
              disabled={pending}
            >
              {pending
                ? "Updating…"
                : watched
                  ? "Remove from watchlist"
                  : "Add to watchlist"}
            </button>
          </p>
          {actionError ? (
            <p className={styles.error} role="alert">
              {actionError}
            </p>
          ) : null}

          <section id="market-data" aria-label="Market data">
            <h2 className={styles.subhead}>Market data</h2>
            <div className={styles.detailGrid}>
              <div className={styles.detailRow}>
                <span className={styles.detailLabel}>Type</span>
                <span className={styles.detailValue}>
                  {instrumentTypeLabel(detail.instrument_type)}
                </span>
              </div>
              <div className={styles.detailRow}>
                <span className={styles.detailLabel}>Exchange</span>
                <span className={styles.detailValue}>
                  {detail.exchange ?? "—"}
                </span>
              </div>
              <div className={styles.detailRow}>
                <span className={styles.detailLabel}>Currency</span>
                <span className={styles.detailValue}>{detail.currency}</span>
              </div>
              <div className={styles.detailRow}>
                <span className={styles.detailLabel}>Quote</span>
                <span
                  className={
                    isMissingQuote(detail.quote.availability)
                      ? `${styles.detailValue} ${styles.missing}`
                      : styles.detailValue
                  }
                >
                  {isMissingQuote(detail.quote.availability)
                    ? quoteAvailabilityLabel(detail.quote.availability)
                    : formatUsdPrice(detail.quote.price)}
                </span>
              </div>
              <div className={styles.detailRow}>
                <span className={styles.detailLabel}>As of</span>
                <span className={styles.detailValue}>
                  {formatAsOf(detail.quote.as_of)}
                </span>
              </div>
              <div className={styles.detailRow}>
                <span className={styles.detailLabel}>Cadence</span>
                <span className={styles.detailValue}>
                  {isMissingQuote(detail.quote.availability)
                    ? "—"
                    : cadenceLabel(detail.quote.cadence)}
                </span>
              </div>
              <div className={styles.detailRow}>
                <span className={styles.detailLabel}>Source</span>
                <span className={styles.detailValue}>
                  {detail.quote.source ?? "—"}
                </span>
              </div>
            </div>

            <p className={styles.note}>{freshnessSummary(detail.quote)}</p>
            {nonProductionDataNotice(detail.market_data_provider) ? (
              <p className={styles.note}>
                {nonProductionDataNotice(detail.market_data_provider)}
              </p>
            ) : null}

            {history && history.points.length > 0 ? (
              <>
                <h3 className={styles.subhead}>Price history</h3>
                <PriceHistoryChart
                  points={history.points}
                  currency={detail.currency}
                  source={history.source}
                  adjustmentPolicy={history.adjustment_policy}
                />
              </>
            ) : null}

            {detail && !history && !isMissingQuote(detail.quote.availability) ? (
              <p className={styles.note} role="status">
                Historical prices are unavailable for this instrument.
              </p>
            ) : null}
          </section>

          <section
            id="research"
            className={styles.researchSection}
            aria-label="Research"
          >
            <h2 className={styles.headline}>Research</h2>
            <p className={styles.researchIntro}>{RESEARCH_FRAMING}</p>
            {researchError ? (
              <p className={styles.error} role="alert">
                {researchError}
              </p>
            ) : null}

            <div className={styles.lenses}>
              {RESEARCH_HORIZONS.map((meta) => {
                const lens = lensFor(meta.code);
                const status = lens?.status ?? "EMPTY";
                const showReady = canShowReadyResearch(lens);
                return (
                  <article
                    key={meta.code}
                    className={styles.lens}
                    aria-label={`${meta.title} research`}
                  >
                    <h3 className={styles.lensTitle}>{meta.title}</h3>
                    <p className={styles.lensMeta}>
                      Horizon: {meta.definition} · {lensStatusLabel(status)}
                    </p>

                    {status === "READY" && !showReady ? (
                      <p className={styles.note} role="status">
                        {readyResearchWithheldReason(lens) === "PROHIBITED_LANGUAGE"
                          ? "Research was withheld: the generated text contained directive language Atlas does not present."
                          : "Research is not shown without linked evidence."}
                      </p>
                    ) : null}

                    {showReady && lens ? (
                      <>
                        <p className={styles.lensMeta}>
                          Generated at{" "}
                          {lens.generated_at
                            ? formatAsOf(lens.generated_at)
                            : "—"}
                          {lens.model_version
                            ? ` · Model ${lens.model_version}`
                            : null}
                          {lens.prompt_version
                            ? ` · Prompt ${lens.prompt_version}`
                            : null}
                        </p>
                        <p className={styles.lensBody}>{lens.body}</p>
                        <div className={styles.lensActions}>
                          <button
                            type="button"
                            className={styles.buttonSecondary}
                            onClick={() => onToggleProvenance(lens)}
                            disabled={researchPending}
                          >
                            {openProvenanceHorizon === meta.code
                              ? "Hide provenance"
                              : "View Evidence provenance"}
                          </button>
                        </div>
                        {openProvenanceHorizon === meta.code && provenance ? (
                          <div className={styles.provenance}>
                            <p className={styles.provenanceTitle}>
                              Evidence provenance
                            </p>
                            <p className={styles.note}>
                              Provenance lists sources used for this artifact.
                              It does not guarantee correctness.
                            </p>
                            <p className={styles.lensMeta}>
                              Generated at{" "}
                              {provenance.generated_at
                                ? formatAsOf(provenance.generated_at)
                                : "—"}
                              {provenance.model_version
                                ? ` · Model ${provenance.model_version}`
                                : null}
                              {provenance.prompt_version
                                ? ` · Prompt ${provenance.prompt_version}`
                                : null}
                            </p>
                            <ul className={styles.provenanceList}>
                              {provenance.evidence.map((item) => (
                                <li
                                  key={item.id}
                                  className={styles.provenanceItem}
                                >
                                  <span>
                                    {item.source} ({item.source_type})
                                  </span>
                                  <span>
                                    Source as-of:{" "}
                                    {item.source_published_at
                                      ? formatAsOf(item.source_published_at)
                                      : "unavailable"}
                                  </span>
                                  <span>
                                    Captured: {formatAsOf(item.captured_at)}
                                  </span>
                                  <span>{item.claim_excerpt}</span>
                                </li>
                              ))}
                            </ul>
                          </div>
                        ) : null}
                      </>
                    ) : null}

                    {status === "PENDING" ? (
                      <p className={styles.note} role="status">
                        {lens?.message ??
                          "Research generation is in progress."}
                      </p>
                    ) : null}

                    {status === "EMPTY" ? (
                      <>
                        <p className={styles.note}>
                          {lens?.message ??
                            "No research yet for this horizon."}
                        </p>
                        <div className={styles.lensActions}>
                          <button
                            type="button"
                            className={styles.buttonSecondary}
                            onClick={() => onRequestResearch(meta.code)}
                            disabled={researchPending}
                          >
                            Request {meta.title.toLowerCase()} research
                          </button>
                        </div>
                      </>
                    ) : null}

                    {status === "FAILED" || status === "REJECTED" ? (
                      <>
                        <p className={styles.note}>
                          {lens?.message ??
                            "Research is unavailable for this horizon."}
                        </p>
                        <div className={styles.lensActions}>
                          <button
                            type="button"
                            className={styles.buttonSecondary}
                            onClick={() => onRequestResearch(meta.code)}
                            disabled={researchPending}
                          >
                            Retry research
                          </button>
                        </div>
                      </>
                    ) : null}

                    {status === "READY" ? (
                      <div className={styles.lensActions}>
                        <button
                          type="button"
                          className={styles.buttonSecondary}
                          onClick={() => onRequestResearch(meta.code)}
                          disabled={researchPending}
                        >
                          Refresh research
                        </button>
                      </div>
                    ) : null}
                  </article>
                );
              })}
            </div>
            <p className={styles.note}>
              Fixture research corpus only while D7 remains open — not a
              production AI corpus.
            </p>
          </section>

          <section
            id="notes"
            className={styles.notesSection}
            aria-label="Private notes"
          >
            <h2 className={styles.headline}>{NOTES_SECTION_TITLE}</h2>
            <p className={styles.notesIntro}>{NOTES_SECTION_INTRO}</p>
            {/* Persistent live regions so a changed message is still announced. */}
            <div aria-live="assertive" aria-atomic="true">
              {notesError ? <p className={styles.error}>{notesError}</p> : null}
            </div>
            <div aria-live="polite" aria-atomic="true">
              {notesActivity ? (
                <p className={styles.note} ref={notesActivityRef} tabIndex={-1}>
                  {notesActivity}
                </p>
              ) : null}
            </div>

            {notes.length === 0 && !composerOpen ? (
              <>
                <p className={styles.note}>{NOTES_EMPTY_HEADLINE}</p>
                <p className={styles.note}>{NOTES_EMPTY_SUPPORT}</p>
                <div className={styles.noteActions}>
                  <button
                    type="button"
                    className={styles.button}
                    onClick={() => {
                      setComposerOpen(true);
                      setNotesError(null);
                    }}
                    disabled={notesPending}
                  >
                    Add a note
                  </button>
                </div>
              </>
            ) : null}

            {composerOpen ? (
              <div className={styles.noteComposer}>
                <label className={styles.noteMeta} htmlFor="new-note-body">
                  New private note
                </label>
                <textarea
                  id="new-note-body"
                  className={styles.textarea}
                  value={draftBody}
                  onChange={(event) => setDraftBody(event.target.value)}
                  maxLength={MAX_NOTE_BODY_LENGTH}
                  placeholder="Write your own notes about this instrument…"
                  disabled={notesPending}
                />
                <div className={styles.noteActions}>
                  <button
                    type="button"
                    className={styles.button}
                    onClick={onCreateNote}
                    disabled={notesPending || isBlankNoteBody(draftBody)}
                  >
                    {notesPending ? "Saving…" : "Save note"}
                  </button>
                  <button
                    type="button"
                    className={styles.buttonSecondary}
                    onClick={() => {
                      setComposerOpen(false);
                      setDraftBody("");
                      setNotesError(null);
                    }}
                    disabled={notesPending}
                  >
                    Cancel
                  </button>
                </div>
              </div>
            ) : null}

            {notes.length > 0 ? (
              <>
                {!composerOpen ? (
                  <div className={styles.noteActions}>
                    <button
                      type="button"
                      className={styles.buttonSecondary}
                      onClick={() => {
                        setComposerOpen(true);
                        setNotesError(null);
                      }}
                      disabled={notesPending}
                    >
                      Add another note
                    </button>
                  </div>
                ) : null}
                <ul className={styles.notesList}>
                  {notes.map((note) => (
                    <li key={note.id} className={styles.noteItem}>
                      {editingNoteId === note.id ? (
                        <div className={styles.noteComposer}>
                          <label
                            className={styles.noteMeta}
                            htmlFor={`edit-note-${note.id}`}
                          >
                            Edit private note
                          </label>
                          <textarea
                            id={`edit-note-${note.id}`}
                            className={styles.textarea}
                            value={editBody}
                            onChange={(event) =>
                              setEditBody(event.target.value)
                            }
                            maxLength={MAX_NOTE_BODY_LENGTH}
                            disabled={notesPending}
                          />
                          <div className={styles.noteActions}>
                            <button
                              type="button"
                              className={styles.button}
                              onClick={onSaveEdit}
                              disabled={
                                notesPending || isBlankNoteBody(editBody)
                              }
                            >
                              {notesPending ? "Saving…" : "Save changes"}
                            </button>
                            <button
                              type="button"
                              className={styles.buttonSecondary}
                              onClick={onCancelEdit}
                              disabled={notesPending}
                            >
                              Cancel
                            </button>
                          </div>
                        </div>
                      ) : (
                        <>
                          <p className={styles.noteBody}>{note.body}</p>
                          <p className={styles.noteMeta}>
                            Updated {formatNoteTimestamp(note.updated_at)}
                            {note.created_at !== note.updated_at
                              ? ` · Created ${formatNoteTimestamp(note.created_at)}`
                              : null}
                          </p>
                          <div className={styles.noteActions}>
                            <button
                              type="button"
                              className={styles.buttonSecondary}
                              onClick={() => onStartEdit(note)}
                              disabled={notesPending}
                            >
                              Edit
                            </button>
                            <button
                              type="button"
                              className={styles.buttonSecondary}
                              onClick={() => onDeleteNote(note.id)}
                              disabled={notesPending}
                            >
                              Delete
                            </button>
                          </div>
                        </>
                      )}
                    </li>
                  ))}
                </ul>
              </>
            ) : null}
          </section>
        </>
      ) : null}
    </AppShell>
  );
}
