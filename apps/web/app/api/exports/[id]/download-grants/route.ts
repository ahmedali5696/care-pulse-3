import { exportArtifactRequest } from "../../../../../auth/binary.ts";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

export async function POST(request: Request, context: { params: Promise<{ id: string }> }): Promise<Response> {
  return exportArtifactRequest(request, (await context.params).id, "download-grants");
}
