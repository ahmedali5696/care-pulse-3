import { getTranslations } from "next-intl/server";
import type { ReactNode } from "react";

export async function generateMetadata() {
  const t = await getTranslations("Auth");
  return { title: t("recoveryTitle") };
}

export default function RouteLayout({ children }: { children: ReactNode }) {
  return children;
}
