import type { QueueEntry, QueueLane } from "./queue-model";

// Current queue fact only: the Routine missed-turn cursor has passed this
// booking number. It never classifies the row's check-in as historically late.
export function missedTurn(entry: QueueEntry, lane: QueueLane): boolean {
  return entry.classification === "ROUTINE" && lane.routine_cursor > 0 &&
    entry.booking_number <= lane.routine_cursor;
}
