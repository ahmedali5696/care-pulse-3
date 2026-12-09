import type { Metadata } from "next";
import type { ReactNode } from "react";
import Script from "next/script";
import { NextIntlClientProvider } from "next-intl";
import { getLocale, getMessages } from "next-intl/server";
import { proofBootstrap } from "./auth/proof-bootstrap";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "CarePulse", template: "%s | CarePulse" },
  description: "CarePulse application foundation",
};

export default async function RootLayout({ children }: Readonly<{ children: ReactNode }>) {
  const [locale, messages] = await Promise.all([getLocale(), getMessages()]);
  return (
    <html lang={locale} dir={locale === "ar" ? "rtl" : "ltr"}>
      <body>
        <Script id="auth-proof-bootstrap" strategy="beforeInteractive">{proofBootstrap}</Script>
        <NextIntlClientProvider locale={locale} messages={messages}>
          {children}
        </NextIntlClientProvider>
      </body>
    </html>
  );
}
