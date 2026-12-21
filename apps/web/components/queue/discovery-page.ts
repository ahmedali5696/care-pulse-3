// A discovery page is valid when it fits the requested limit and the rows that
// remain after its offset; an offset beyond the total is a valid empty page
// that the caller clamps back to the last real page.
export function validDiscoveryPage(offset: number, total: number, limit: number, count: number): boolean {
  return count <= limit && count <= Math.max(0, total - Math.min(offset, total));
}
