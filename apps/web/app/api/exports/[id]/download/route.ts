import { exportArtifactRequest } from "../../../../../auth/binary.ts";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

export async function GET(request: Request, context: { params: Promise<{ id: string }> }): Promise<Response> {
  return exportArtifactRequest(request, (await context.params).id, "download");
}
