// A control receipt proves the requested transition at its revision. A strictly
// newer authorized revision is a later change, not a conflict, so it is reported
// as current state; a null result keeps the recovery obligation open.
export type ControlReconciliation = {
  committed: { paused: boolean; control_revision: number };
  current: { paused: boolean; control_revision: number };
};

export function reconcileControl(
  requested: { paused: boolean; control_revision: number },
  receipt: { paused: boolean; control_revision: number },
  current: { paused: boolean; control_revision: number },
): ControlReconciliation | null {
  if (receipt.paused !== requested.paused || current.control_revision < receipt.control_revision ||
    (current.control_revision === receipt.control_revision && current.paused !== receipt.paused)) {
    return null;
  }
  return {
    committed: { paused: receipt.paused, control_revision: receipt.control_revision },
    current: { paused: current.paused, control_revision: current.control_revision },
  };
}
