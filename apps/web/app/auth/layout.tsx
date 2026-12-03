import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import type { ReactNode } from "react";
import { LocaleSwitcher } from "../../components/locale-switcher";
import styles from "./auth.module.css";

export const metadata: Metadata = { referrer: "no-referrer" };

export default async function AuthLayout({ children }: { children: ReactNode }) {
  const t = await getTranslations("Auth");
  return (
    <div className={styles.layout}>
      <header className={styles.header}>
        <div className={styles.identity}>
          <strong>{t("brand")}</strong>
          <span>{t("workspaceAccess")}</span>
        </div>
        <LocaleSwitcher />
      </header>
      <main className={styles.main}>{children}</main>
    </div>
  );
}
