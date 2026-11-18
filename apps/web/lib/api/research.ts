/**
 * Research + Evidence API client (Stage 8).
 * Sourced summarisation only — no recommendations or predictions.
 */

import { atlasFetch } from "./client";

export type ResearchHorizon = "SHORT" | "MEDIUM" | "LONG";

export type ResearchLensStatus =
  | "EMPTY"
  | "PENDING"
  | "READY"
  | "REJECTED"
  | "FAILED";

export type ResearchLens = {
  horizon: ResearchHorizon;
  status: ResearchLensStatus;
  artifact_id: string | null;
  body: string | null;
  generated_at: string | null;
  model_version: string | null;
  prompt_version: string | null;
  evidence_ids: string[];
  message: string | null;
};

export type ResearchLensesResponse = {
  instrument_id: string;
  symbol: string;
  lenses: ResearchLens[];
};

export type GenerateResearchResponse = {
  artifact_id: string;
  status: string;
};

export type EvidenceItem = {
  id: string;
  source: string;
  source_type: string;
  source_url: string | null;
  source_published_at: string | null;
  captured_at: string;
  instrument_id: string | null;
  horizon: string | null;
  claim_excerpt: string;
  model_version: string | null;
  prompt_version: string | null;
  created_at: string;
};

export type ArtifactEvidenceResponse = {
  artifact_id: string;
  horizon: string;
  status: string;
  generated_at: string | null;
  model_version: string | null;
  prompt_version: string | null;
  evidence: EvidenceItem[];
};

export type EvidenceDetail = EvidenceItem & {
  generated_artifact_id: string | null;
  integrity_hash: string | null;
};

export async function fetchResearchLenses(
  idOrSymbol: string,
): Promise<ResearchLensesResponse> {
  return atlasFetch<ResearchLensesResponse>(
    `/api/v1/research/${encodeURIComponent(idOrSymbol)}`,
  );
}

export async function fetchResearchLens(
  idOrSymbol: string,
  horizon: ResearchHorizon,
): Promise<ResearchLens> {
  const q = new URLSearchParams({ horizon });
  return atlasFetch<ResearchLens>(
    `/api/v1/research/${encodeURIComponent(idOrSymbol)}?${q.toString()}`,
  );
}

export async function generateResearch(
  idOrSymbol: string,
  horizon: ResearchHorizon,
): Promise<GenerateResearchResponse> {
  return atlasFetch<GenerateResearchResponse>(
    `/api/v1/research/${encodeURIComponent(idOrSymbol)}/generate`,
    {
      method: "POST",
      body: { horizon },
    },
  );
}

export async function fetchArtifactEvidence(
  artifactId: string,
): Promise<ArtifactEvidenceResponse> {
  return atlasFetch<ArtifactEvidenceResponse>(
    `/api/v1/research/artifacts/${encodeURIComponent(artifactId)}/evidence`,
  );
}

export async function fetchEvidence(
  evidenceId: string,
): Promise<EvidenceDetail> {
  return atlasFetch<EvidenceDetail>(
    `/api/v1/evidence/${encodeURIComponent(evidenceId)}`,
  );
}
