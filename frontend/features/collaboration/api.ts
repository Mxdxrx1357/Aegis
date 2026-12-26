import { apiFetch } from "@/lib/api";

import type { Comment, CommentTargetType, ShareLink } from "./types";

export function listComments(
  workspaceId: string,
  targetType: CommentTargetType,
  targetId: string,
): Promise<Comment[]> {
  const params = new URLSearchParams({
    target_type: targetType,
    target_id: targetId,
  });
  return apiFetch<Comment[]>(
    `/workspaces/${workspaceId}/comments/?${params.toString()}`,
  );
}

export function createComment(
  workspaceId: string,
  targetType: CommentTargetType,
  targetId: string,
  body: string,
): Promise<Comment> {
  return apiFetch<Comment>(`/workspaces/${workspaceId}/comments/`, {
    method: "POST",
    body: JSON.stringify({ target_type: targetType, target_id: targetId, body }),
  });
}

export function deleteComment(
  workspaceId: string,
  commentId: string,
): Promise<void> {
  return apiFetch<void>(
    `/workspaces/${workspaceId}/comments/${commentId}/`,
    { method: "DELETE" },
  );
}

export function listShareLinks(
  workspaceId: string,
  backtestRunId?: string,
): Promise<ShareLink[]> {
  const query = backtestRunId
    ? `?backtest_run_id=${encodeURIComponent(backtestRunId)}`
    : "";
  return apiFetch<ShareLink[]>(`/workspaces/${workspaceId}/share-links/${query}`);
}

export function revokeShareLink(
  workspaceId: string,
  linkId: string,
): Promise<void> {
  return apiFetch<void>(
    `/workspaces/${workspaceId}/share-links/${linkId}/`,
    { method: "DELETE" },
  );
}

export function createBacktestShareLink(
  workspaceId: string,
  backtestRunId: string,
  expiresInDays: number,
): Promise<ShareLink> {
  return apiFetch<ShareLink>(`/workspaces/${workspaceId}/share-links/`, {
    method: "POST",
    body: JSON.stringify({
      backtest_run_id: backtestRunId,
      expires_in_days: expiresInDays,
    }),
  });
}
