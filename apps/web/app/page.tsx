import ClinicLayout from "./(clinic)/layout";
import { ClinicWorkspace } from "../components/clinic-shell";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

export default function HomePage() {
  return <ClinicLayout><ClinicWorkspace /></ClinicLayout>;
}
