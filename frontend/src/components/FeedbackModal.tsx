import { useState } from "react";
import { MessageSquarePlus, Star, X } from "lucide-react";
import { transitApi } from "../api/client";

interface FeedbackModalProps {
  open: boolean;
  defaultTargetId?: string | null;
  onClose: () => void;
}

export function FeedbackModal({ open, defaultTargetId, onClose }: FeedbackModalProps) {
  const [targetType, setTargetType] = useState<"route" | "stop" | "ticketing" | "app" | "other">("route");
  const [rating, setRating] = useState(5);
  const [comment, setComment] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [doneMsg, setDoneMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (comment.trim().length < 2) return;
    setSubmitting(true);
    setError(null);
    try {
      await transitApi.submitFeedback({
        target_type: targetType,
        target_id: defaultTargetId || null,
        rating,
        comment: comment.trim(),
      });
      setDoneMsg("Thank you! Your feedback has been recorded for review.");
      setComment("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not submit feedback.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-xs">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-5 shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-100 pb-3">
          <h3 className="inline-flex items-center gap-1.5 text-sm font-bold text-slate-900">
            <MessageSquarePlus className="h-4 w-4 text-indigo-600" />
            Route & Data Feedback
          </h3>
          <button type="button" onClick={onClose} className="rounded-lg p-1 text-slate-500 hover:bg-slate-100">
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={submit} className="mt-4 space-y-3 text-xs">
          <div>
            <label className="mb-1 block font-semibold text-slate-700">Feedback Category</label>
            <select
              value={targetType}
              onChange={(e) => setTargetType(e.target.value as typeof targetType)}
              className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-2"
            >
              <option value="route">Route Timing / Transfers</option>
              <option value="stop">Stop / Interchange Details</option>
              <option value="ticketing">Ticketing / Fare Info</option>
              <option value="app">App Experience</option>
              <option value="other">Other</option>
            </select>
          </div>

          <div>
            <label className="mb-1 block font-semibold text-slate-700">Rating</label>
            <div className="flex gap-1.5">
              {[1, 2, 3, 4, 5].map((n) => (
                <button
                  key={n}
                  type="button"
                  onClick={() => setRating(n)}
                  className={`rounded-lg border p-1.5 ${
                    n <= rating ? "border-amber-300 bg-amber-50 text-amber-500" : "border-slate-200 text-slate-300"
                  }`}
                >
                  <Star className="h-4 w-4 fill-current" />
                </button>
              ))}
            </div>
          </div>

          <div>
            <label className="mb-1 block font-semibold text-slate-700">Comments</label>
            <textarea
              rows={3}
              required
              minLength={2}
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              placeholder="Share route accuracy feedback, fare discrepancy, or suggestion..."
              className="w-full rounded-xl border border-slate-200 p-2.5 outline-none focus:border-indigo-500"
            />
          </div>

          {error && <p className="text-rose-600">{error}</p>}
          {doneMsg && <p className="font-semibold text-emerald-700">{doneMsg}</p>}

          <div className="flex justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={onClose}
              className="rounded-xl border border-slate-200 px-3 py-2 font-semibold text-slate-700"
            >
              Close
            </button>
            <button
              type="submit"
              disabled={submitting || comment.trim().length < 2}
              className="rounded-xl bg-indigo-600 px-4 py-2 font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              {submitting ? "Submitting..." : "Submit Feedback"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
