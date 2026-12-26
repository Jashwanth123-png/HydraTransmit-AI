import { useEffect, useState } from "react";
import { Bell, Bookmark, CheckSquare, Clock, ExternalLink, Plus, Square, Trash2, XCircle } from "lucide-react";
import { transitApi } from "../api/client";
import type {
  Language,
  SavedJourney,
  TravelChecklist,
  TravelReminder,
} from "../types/transit";

interface SavedWorkspaceProps {
  lang: Language;
  onReopenJourney: (journey: SavedJourney) => void;
}

export function SavedWorkspace({ onReopenJourney }: SavedWorkspaceProps) {
  const [journeys, setJourneys] = useState<SavedJourney[]>([]);
  const [checklists, setChecklists] = useState<TravelChecklist[]>([]);
  const [reminders, setReminders] = useState<TravelReminder[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [newChecklistTitle, setNewChecklistTitle] = useState("");
  const [newItemTexts, setNewItemTexts] = useState<Record<string, string>>({});
  const [remTitle, setRemTitle] = useState("");
  const [remWhen, setRemWhen] = useState("2026-12-24T08:30");

  const loadAll = async () => {
    setLoading(true);
    setError(null);
    try {
      const [j, c, r] = await Promise.all([
        transitApi.listJourneys(),
        transitApi.listChecklists(),
        transitApi.listReminders(),
      ]);
      setJourneys(j.journeys);
      setChecklists(c.checklists);
      setReminders(r.reminders);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load saved items.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleDeleteJourney = async (id: string) => {
    await transitApi.deleteJourney(id);
    setJourneys((prev) => prev.filter((j) => j.journey_id !== id));
  };

  const handleCreateChecklist = async (e: React.FormEvent) => {
    e.preventDefault();
    const title = newChecklistTitle.trim() || "Transit Checklist";
    const res = await transitApi.createChecklist(title, [
      { text: "Carry Metro Smart Card / QR ticket", done: false, category: "ticket" },
      { text: "Keep UPI or small change for TGSRTC bus", done: false, category: "payment" },
      { text: "Verify UTS ticket before boarding MMTS", done: false, category: "ticket" },
      { text: "Phone charged / offline screenshot saved", done: false, category: "prep" },
    ]);
    setChecklists((prev) => [res.checklist, ...prev]);
    setNewChecklistTitle("");
  };

  const handleToggleItem = async (chk: TravelChecklist, itemId: string) => {
    const updatedItems = chk.items.map((it) =>
      it.item_id === itemId ? { ...it, done: !it.done } : it
    );
    const res = await transitApi.updateChecklist(chk.checklist_id, updatedItems);
    setChecklists((prev) => prev.map((c) => (c.checklist_id === chk.checklist_id ? res.checklist : c)));
  };

  const handleAddChecklistItem = async (chk: TravelChecklist) => {
    const text = (newItemTexts[chk.checklist_id] || "").trim();
    if (!text) return;
    const updatedItems = [
      ...chk.items,
      { item_id: `ITEM_${Date.now()}`, text, done: false, category: "custom" },
    ];
    const res = await transitApi.updateChecklist(chk.checklist_id, updatedItems);
    setChecklists((prev) => prev.map((c) => (c.checklist_id === chk.checklist_id ? res.checklist : c)));
    setNewItemTexts((prev) => ({ ...prev, [chk.checklist_id]: "" }));
  };

  const handleDeleteChecklist = async (id: string) => {
    await transitApi.deleteChecklist(id);
    setChecklists((prev) => prev.filter((c) => c.checklist_id !== id));
  };

  const handleCreateReminder = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!remTitle.trim() || !remWhen.trim()) return;
    const res = await transitApi.createReminder(remTitle.trim(), remWhen);
    setReminders((prev) => [...prev, res.reminder]);
    setRemTitle("");
  };

  const handleToggleReminder = async (rem: TravelReminder) => {
    const res = await transitApi.toggleReminder(rem.reminder_id, !rem.completed);
    setReminders((prev) => prev.map((r) => (r.reminder_id === rem.reminder_id ? res.reminder : r)));
  };

  const handleCancelReminder = async (rem: TravelReminder) => {
    const res = await transitApi.updateReminder(rem.reminder_id, { status: "cancelled" });
    setReminders((prev) => prev.map((r) => (r.reminder_id === rem.reminder_id ? res.reminder : r)));
  };

  const handleDeleteReminder = async (id: string) => {
    await transitApi.deleteReminder(id);
    setReminders((prev) => prev.filter((r) => r.reminder_id !== id));
  };

  if (loading) {
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-6 text-center text-xs text-slate-500">
        Loading your saved journeys, checklists, and reminders...
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700">{error}</div>
      )}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        {/* Saved Journey History */}
        <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="inline-flex items-center gap-1.5 text-sm font-bold text-slate-900">
              <Bookmark className="h-4 w-4 text-indigo-600" />
              Saved Journeys ({journeys.length})
            </h2>
          </div>

          {journeys.length === 0 ? (
            <p className="rounded-xl bg-slate-50 p-3 text-xs text-slate-500">
              No saved journeys yet. Plan a route and click &ldquo;Save Trip&rdquo; to store it under your anonymous browser ID.
            </p>
          ) : (
            <ul className="space-y-2.5">
              {journeys.map((j) => (
                <li key={j.journey_id} className="rounded-xl border border-slate-100 bg-slate-50 p-3 text-xs">
                  <div className="font-bold text-slate-900">{j.label}</div>
                  <div className="mt-1 text-[11px] text-slate-600">
                    {j.selected_route?.total_time_mins ?? "-"} mins · ₹
                    {Math.round(j.selected_route?.total_fare_inr ?? 0)} ·{" "}
                    {j.selected_route?.transfers ?? 0} transfers
                  </div>
                  {j.departure_at && (
                    <div className="mt-1 inline-flex items-center gap-1 rounded-md bg-indigo-50 px-1.5 py-0.5 text-[10px] font-semibold text-indigo-700">
                      <Clock className="h-3 w-3" />
                      <span>
                        {new Date(j.departure_at).toLocaleString("en-IN", {
                          timeZone: "Asia/Kolkata",
                          day: "2-digit",
                          month: "short",
                          hour: "2-digit",
                          minute: "2-digit",
                        })}{" "}
                        IST
                      </span>
                      {j.auto_remind && <span>· Auto Alert</span>}
                    </div>
                  )}
                  <div className="mt-2 flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => onReopenJourney(j)}
                      className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-indigo-700"
                    >
                      <ExternalLink className="h-3 w-3" />
                      Reopen
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDeleteJourney(j.journey_id)}
                      className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-rose-700 hover:bg-rose-50"
                    >
                      <Trash2 className="h-3 w-3" />
                      Delete
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>

        {/* Travel Checklists */}
        <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
          <h2 className="mb-3 inline-flex items-center gap-1.5 text-sm font-bold text-slate-900">
            <CheckSquare className="h-4 w-4 text-emerald-600" />
            Travel Checklists ({checklists.length})
          </h2>

          <form onSubmit={handleCreateChecklist} className="mb-3 flex gap-1.5">
            <input
              type="text"
              value={newChecklistTitle}
              onChange={(e) => setNewChecklistTitle(e.target.value)}
              placeholder="Checklist title (optional)"
              className="flex-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs outline-none focus:border-indigo-500"
            />
            <button
              type="submit"
              className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
            >
              <Plus className="h-3.5 w-3.5" />
              New
            </button>
          </form>

          <div className="space-y-3">
            {checklists.map((chk) => (
              <div key={chk.checklist_id} className="rounded-xl border border-slate-100 bg-slate-50 p-3 text-xs">
                <div className="mb-2 flex items-center justify-between gap-2">
                  <span className="font-bold text-slate-900">{chk.title}</span>
                  <button
                    type="button"
                    onClick={() => handleDeleteChecklist(chk.checklist_id)}
                    className="text-slate-400 hover:text-rose-600"
                    title="Delete checklist"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>

                <ul className="space-y-1.5">
                  {chk.items.map((it) => (
                    <li key={it.item_id}>
                      <button
                        type="button"
                        onClick={() => handleToggleItem(chk, it.item_id)}
                        className="flex w-full items-start gap-2 text-left"
                      >
                        {it.done ? (
                          <CheckSquare className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                        ) : (
                          <Square className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-400" />
                        )}
                        <span className={it.done ? "text-slate-400 line-through" : "text-slate-700"}>
                          {it.text}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>

                <div className="mt-2 flex gap-1.5">
                  <input
                    type="text"
                    value={newItemTexts[chk.checklist_id] || ""}
                    onChange={(e) =>
                      setNewItemTexts((prev) => ({ ...prev, [chk.checklist_id]: e.target.value }))
                    }
                    placeholder="Add item..."
                    className="flex-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-[11px]"
                  />
                  <button
                    type="button"
                    onClick={() => handleAddChecklistItem(chk)}
                    className="rounded-md bg-slate-800 px-2 py-1 text-[11px] font-semibold text-white"
                  >
                    Add
                  </button>
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* Reminders */}
        <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
          <h2 className="mb-3 inline-flex items-center gap-1.5 text-sm font-bold text-slate-900">
            <Bell className="h-4 w-4 text-amber-600" />
            Trip Reminders ({reminders.length})
          </h2>

          <form onSubmit={handleCreateReminder} className="mb-3 space-y-2 rounded-xl bg-slate-50 p-2.5">
            <input
              type="text"
              value={remTitle}
              onChange={(e) => setRemTitle(e.target.value)}
              placeholder="e.g. Board 08:30 Metro at Miyapur"
              className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs outline-none focus:border-indigo-500"
            />
            <div className="flex gap-1.5">
              <input
                type="datetime-local"
                value={remWhen}
                onChange={(e) => setRemWhen(e.target.value)}
                className="flex-1 rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs"
              />
              <button
                type="submit"
                disabled={!remTitle.trim()}
                className="rounded-lg bg-amber-600 px-3 py-1 text-xs font-semibold text-white hover:bg-amber-700 disabled:opacity-50"
              >
                Add
              </button>
            </div>
          </form>

          <ul className="space-y-2">
            {reminders.map((rem) => (
              <li
                key={rem.reminder_id}
                className="flex items-start justify-between gap-2 rounded-xl border border-slate-100 bg-slate-50 p-2.5 text-xs"
              >
                <button
                  type="button"
                  onClick={() => handleToggleReminder(rem)}
                  className="flex flex-1 items-start gap-2 text-left"
                >
                  {rem.completed ? (
                    <CheckSquare className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                  ) : (
                    <Square className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-400" />
                  )}
                  <div>
                    <div className={rem.completed ? "font-medium text-slate-400 line-through" : "font-semibold text-slate-800"}>
                      {rem.title}
                    </div>
                    <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[10px]">
                      <span className="text-slate-500">
                        {new Date(rem.remind_at).toLocaleString("en-IN", {
                          timeZone: "Asia/Kolkata",
                          day: "2-digit",
                          month: "short",
                          hour: "2-digit",
                          minute: "2-digit",
                        })}{" "}
                        IST
                      </span>
                      {rem.kind && rem.kind !== "manual" && (
                        <span className="rounded bg-indigo-100 px-1.5 py-0.5 font-bold text-indigo-700">
                          {rem.kind === "auto_30m" ? "Auto 30m" : "Auto 10m"}
                        </span>
                      )}
                      {rem.status && (
                        <span
                          className={`rounded px-1.5 py-0.5 font-bold capitalize ${
                            rem.status === "sent"
                              ? "bg-emerald-100 text-emerald-700"
                              : rem.status === "scheduled"
                              ? "bg-amber-100 text-amber-800"
                              : rem.status === "cancelled"
                              ? "bg-slate-200 text-slate-600"
                              : rem.status === "expired"
                              ? "bg-rose-100 text-rose-700"
                              : "bg-emerald-50 text-emerald-700"
                          }`}
                        >
                          {rem.status}
                        </span>
                      )}
                    </div>
                  </div>
                </button>
                <div className="flex shrink-0 items-center gap-1">
                  {rem.status === "scheduled" && (
                    <button
                      type="button"
                      onClick={() => handleCancelReminder(rem)}
                      title="Cancel scheduled reminder"
                      className="text-slate-400 hover:text-amber-600"
                    >
                      <XCircle className="h-3.5 w-3.5" />
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => handleDeleteReminder(rem.reminder_id)}
                    title="Delete reminder"
                    className="text-slate-400 hover:text-rose-600"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}
