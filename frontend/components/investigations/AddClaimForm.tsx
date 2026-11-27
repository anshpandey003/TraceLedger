"use client";

import { useState, type FormEvent } from "react";

import { apiPost } from "@/lib/api/client";
import type { Claim } from "@/lib/types/claim";

type AddClaimFormProps = {
  investigationId: string;
  onCreated: () => void;
};

type ClaimCreatePayload = {
  text: string;
  scope: string | null;
  as_of: string;
};

export default function AddClaimForm({
  investigationId,
  onCreated,
}: AddClaimFormProps) {
  const [text, setText] = useState("");
  const [scope, setScope] = useState("");
  const [asOf, setAsOf] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const claimText = text.trim();

    if (!claimText || !asOf) {
      setError("Claim statement and verification date are required.");
      return;
    }

    try {
      setLoading(true);
      setError(null);
      setSuccess(false);

      const payload: ClaimCreatePayload = {
        text: claimText,
        scope: scope.trim() || null,
        as_of: new Date(`${asOf}T00:00:00`).toISOString(),
      };

      await apiPost<Claim, ClaimCreatePayload>(
        `/investigations/${investigationId}/claims/`,
        payload,
      );

      setText("");
      setScope("");
      setAsOf("");
      setSuccess(true);

      onCreated();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to create claim.",
      );
    } finally {
      setLoading(false);
    }
  }

  const fieldClass =
    "w-full rounded-lg border border-[var(--border)] bg-[var(--surface)] px-4 py-3 text-sm text-[var(--foreground)] outline-none transition focus:border-[var(--accent)] focus:ring-2 focus:ring-[var(--accent)]/20 disabled:opacity-60";

  return (
    <section
      className="claim-form-section w-full"
      style={{ marginBottom: "24px" }}
    >
      <div className="panel-header compact mb-5">
        <div>
          <h3>Add a claim</h3>
          <p>Define a statement that TraceLedger should verify.</p>
        </div>
      </div>

      <form
        className="flex w-full flex-col gap-5"
        onSubmit={handleSubmit}
      >
        {/* Claim statement */}
        <div className="flex w-full flex-col gap-2">
          <label
            htmlFor="claim-text"
            className="text-sm font-medium"
          >
            Claim statement <span className="text-red-500">*</span>
          </label>

          <textarea
            id="claim-text"
            className={`${fieldClass} min-h-[120px] resize-none leading-6`}
            value={text}
            onChange={(event) => setText(event.target.value)}
            placeholder="Example: Company X offered refunds up to ₹25,000 in January 2026."
            rows={4}
            required
            disabled={loading}
          />

          <p className="text-xs opacity-65">
            Enter the exact statement you want TraceLedger to investigate.
          </p>
        </div>

        {/* Verification scope */}
        <div className="flex w-full flex-col gap-2">
          <label
            htmlFor="claim-scope"
            className="text-sm font-medium"
          >
            Verification scope
          </label>

          <textarea
            id="claim-scope"
            className={`${fieldClass} min-h-[90px] resize-none leading-6`}
            value={scope}
            onChange={(event) => setScope(event.target.value)}
            placeholder="Specify sources, jurisdiction, timeframe, context, or restrictions for the investigation."
            rows={3}
            disabled={loading}
          />

          <p className="text-xs opacity-65">
            Optional — narrow down how the claim should be evaluated.
          </p>
        </div>

        {/* Verification date */}
        <div className="flex w-full flex-col gap-2">
          <label
            htmlFor="claim-as-of"
            className="text-sm font-medium"
          >
            Verify as of <span className="text-red-500">*</span>
          </label>

          <input
            id="claim-as-of"
            type="date"
            className={`${fieldClass} min-h-11`}
            value={asOf}
            onChange={(event) => setAsOf(event.target.value)}
            required
            disabled={loading}
          />

          <p className="text-xs opacity-65">
            The date against which the claim&apos;s validity should be assessed.
          </p>
        </div>

        {/* Feedback */}
        {error && (
          <div
            className="rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-400"
            role="alert"
          >
            {error}
          </div>
        )}

        {success && (
          <div
            className="rounded-lg border border-green-500/30 bg-green-500/10 p-3 text-sm text-green-400"
            role="status"
          >
            Claim created successfully.
          </div>
        )}

        {/* Submit */}
        <div className="flex w-full flex-wrap items-center gap-3 pt-1">
          <button
            type="submit"
            className="primary-button min-h-11 px-5"
            disabled={loading}
          >
            {loading ? "Creating claim..." : "+ Create claim"}
          </button>
        </div>
      </form>
    </section>
  );
}