import { attachmentRequest } from "../../../../auth/binary.ts";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

type RouteContext = { params: Promise<{ path?: string[] }> };

async function dispatch(request: Request, context: RouteContext): Promise<Response> {
  return attachmentRequest(request, (await context.params).path ?? []);
}

export const GET = dispatch;
export const POST = dispatch;
