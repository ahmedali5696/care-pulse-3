import { ClinicWorkspace } from "../../components/clinic-shell";
import { getTranslations } from "next-intl/server";

export async function generateMetadata() {
  const t = await getTranslations("shell");
  return { title: t("workspace") };
}

export default function HomePage() {
  return <ClinicWorkspace />;
}
