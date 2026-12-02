import { eventSnapshot } from "../../../../auth/sse.ts";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

export async function GET(request: Request) {
  return eventSnapshot(request);
}
