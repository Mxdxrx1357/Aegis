"use client";

import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import { errorMessage } from "@/lib/api";

import { createComment, deleteComment, listComments } from "./api";
import type { Comment, CommentTargetType } from "./types";

type Props = {
  workspaceId: string;
  targetType: CommentTargetType;
  targetId: string;
};

export default function CommentsPanel({ workspaceId, targetType, targetId }: Props) {
  const [comments, setComments] = useState<Comment[]>([]);
  const [body, setBody] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!workspaceId || !targetId) return;
    let active = true;
    setError(null);
    listComments(workspaceId, targetType, targetId)
      .then((list) => {
        if (active) setComments(list);
      })
      .catch((err) => {
        if (active) setError(errorMessage(err));
      });
    return () => {
      active = false;
    };
  }, [workspaceId, targetType, targetId]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!body.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const created = await createComment(
        workspaceId,
        targetType,
        targetId,
        body.trim(),
      );
      setComments((current) => [created, ...current]);
      setBody("");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete(commentId: string) {
    setError(null);
    try {
      await deleteComment(workspaceId, commentId);
      setComments((current) => current.filter((item) => item.id !== commentId));
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  return (
    <section className="comments-panel" aria-label="Comments">
      <h3>Comments</h3>
      {error ? (
        <p className="error" role="alert">
          {error}
        </p>
      ) : null}
      <form onSubmit={handleSubmit} className="row">
        <div className="field grow">
          <label htmlFor={`comment-${targetType}-${targetId}`}>Add a comment</label>
          <input
            id={`comment-${targetType}-${targetId}`}
            value={body}
            onChange={(event) => setBody(event.target.value)}
            maxLength={2000}
          />
        </div>
        <div className="field">
          <button type="submit" disabled={busy || !body.trim()}>
            {busy ? "Posting…" : "Post comment"}
          </button>
        </div>
      </form>
      {comments.length === 0 ? (
        <p className="muted">No comments yet.</p>
      ) : (
        <ul className="comment-list">
          {comments.map((comment) => (
            <li key={comment.id} className="comment-item">
              <p>{comment.body}</p>
              <p className="muted">
                {comment.author_email ?? "Unknown author"} on{" "}
                {new Date(comment.created_at).toLocaleString()}{" "}
                <button
                  type="button"
                  className="secondary"
                  onClick={() => handleDelete(comment.id)}
                >
                  Delete
                </button>
              </p>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
