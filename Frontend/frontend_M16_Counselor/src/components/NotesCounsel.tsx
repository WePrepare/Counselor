/**
 * The mentor, floating over an ended interview's notes: the talk when one is
 * due (`CounselNudge`), and always "go through these notes with me", which
 * opens the walk through the questions that need work.
 *
 * It can be folded down to the mentor's face, so it never sits on the notes
 * a student is reading; the face opens it again.
 */

import { useState } from "react";
import { createPortal } from "react-dom";
import { Link } from "react-router-dom";

import { InterviewerPhoto, candidateIdOf, useSession } from "@ai/core";

import { useCounselors, useSettings } from "../api";
import { CounselNudge } from "./CounselNudge";

/** Wide enough that the open panel clears the notes column. */
const ROOM_FOR_PANEL = 1680;

export function NotesCounsel({ sessionId }: { sessionId: string }) {
  const candidateId = candidateIdOf(useSession());
  const settings = useSettings(candidateId);
  const counselors = useCounselors();
  // 2026-12-10: open only where there is room beside the notes. At 1440 px the
  // 22 rem panel sat on the right edge of every question; there it starts as a
  // small pill — the face and one line — and opens on a click.
  const [folded, setFolded] = useState(() => typeof window !== "undefined" && window.innerWidth < ROOM_FOR_PANEL);
  const who =
    counselors.data?.find((c) => c.id === settings.data?.counselor_id) ?? counselors.data?.find((c) => c.default);
  if (!who) return null;

  const face = (size: string) => (
    <div className={`relative ${size} shrink-0 overflow-hidden rounded-full ring-2 ring-brand/40`}>
      <InterviewerPhoto persona={who.id} name={who.name} fill />
    </div>
  );

  // Floating, it belongs to the window, not to the page it is over (a
  // transformed container measures `fixed` from itself).
  return createPortal(
    folded ? (
      // A square box around the round pill: Rovix finds what sits in the corner by
      // the point 28 px in, which a rounded corner leaves outside every element.
      <div className="fixed bottom-[calc(5rem+env(safe-area-inset-bottom))] left-4 z-40 sm:left-auto sm:right-6 lg:bottom-6">
      <button
        type="button"
        onClick={() => setFolded(false)}
        className="flex items-center gap-2.5 rounded-full border border-brand-line bg-surface-raised p-1.5 shadow-2xl sm:pr-4 transition hover:bg-surface-sunken"
        aria-label={`Go through these notes with ${who.name}`}
        title={`Go through these notes with ${who.name}`}
      >
        {face("h-10 w-10")}
        <span className="hidden text-sm font-medium text-ink sm:inline">Go through with {who.name}</span>
      </button>
      </div>
    ) : (
      <div className="fixed bottom-[calc(5rem+env(safe-area-inset-bottom))] right-6 z-40 lg:bottom-6 flex w-[22rem] flex-col gap-2">
        <CounselNudge className="shadow-2xl" />
        <div className="relative rounded-2xl border border-brand-line bg-surface-raised shadow-2xl">
          <Link
            to={`/counsel/notes/${sessionId}`}
            className="flex items-center gap-3 rounded-2xl p-3 pr-9 text-left transition hover:bg-surface-sunken/40"
          >
            {face("h-14 w-14")}
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold text-ink">Go through these notes with {who.name}</p>
              <p className="mt-0.5 text-xs text-ink-soft">The questions you found hardest, one at a time</p>
            </div>
          </Link>
          <button
            type="button"
            onClick={() => setFolded(true)}
            className="absolute right-2 top-2 rounded-md px-1.5 text-ink-faint hover:bg-surface-sunken hover:text-ink"
            aria-label="Fold away"
          >
            ×
          </button>
        </div>
      </div>
    ),
    document.body,
  );
}
