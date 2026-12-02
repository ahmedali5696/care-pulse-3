import { forwardPrivate } from "../../../../auth/proxy.ts";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

export async function POST(request: Request) {
  return forwardPrivate(request, { path: "/v1/push/subscribe", purpose: "PUSH_SUBSCRIBE", method: "POST", requiredRole: "DOCTOR_OWNER" });
}
