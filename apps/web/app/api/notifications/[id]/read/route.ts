import { notificationRead } from "../../../../../auth/sse.ts";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

export async function POST(request: Request, context: { params: Promise<{ id: string }> }) {
  return notificationRead(request, (await context.params).id);
}
