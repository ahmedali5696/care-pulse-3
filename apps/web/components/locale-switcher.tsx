"use client";

import { useLocale, useTranslations } from "next-intl";
import { useRouter } from "next/navigation";
import { useTransition } from "react";

export function LocaleSwitcher({ onBeforeChange }: { onBeforeChange?: () => boolean } = {}) {
  const locale = useLocale();
  const t = useTranslations("locale");
  const router = useRouter();
  const [pending, startTransition] = useTransition();

  function choose(next: "ar" | "en") {
    if (next === locale || pending || (onBeforeChange && !onBeforeChange())) return;
    const secure = window.location.protocol === "https:" ? "; Secure" : "";
    document.cookie = `NEXT_LOCALE=${next}; Path=/; Max-Age=31536000; SameSite=Lax${secure}`;
    startTransition(() => router.refresh());
  }

  return (
    <div className="locale-switcher" role="group" aria-label={t("label")} aria-busy={pending}>
      <button type="button" lang="en" aria-pressed={locale === "en"} disabled={pending} onClick={() => choose("en")}>English</button>
      <button type="button" lang="ar" aria-pressed={locale === "ar"} disabled={pending} onClick={() => choose("ar")}>العربية</button>
    </div>
  );
}
