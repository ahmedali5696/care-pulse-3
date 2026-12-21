// A collected lane snapshot feeds the placement body, so every page must belong
// to one queue-day identity, total and revision, and the union must repeat no case.
export type LanePageIdentity = {
  queue_day_id: string | null;
  queue_day_revision: number;
  total_waiting: number;
  limit: number;
  offset: number;
  entries: { queue_entry_id: string }[];
};

export function validFirstLanePage(lane: LanePageIdentity): boolean {
  return lane.entries.length === Math.min(lane.limit, lane.total_waiting);
}

export function sameLanePage(first: LanePageIdentity, next: LanePageIdentity, offset: number): boolean {
  return next.queue_day_id === first.queue_day_id &&
    next.queue_day_revision === first.queue_day_revision &&
    next.total_waiting === first.total_waiting &&
    next.offset === offset &&
    next.entries.length === Math.min(first.limit, first.total_waiting - offset);
}

export function completeLaneEntries(total: number, entries: { queue_entry_id: string }[]): boolean {
  return entries.length === total &&
    new Set(entries.map(entry => entry.queue_entry_id)).size === entries.length;
}
