import { cookies, headers } from "next/headers";
import { getRequestConfig } from "next-intl/server";
import ar from "./messages/ar.json";
import en from "./messages/en.json";

function browserLocale(languageHeader: string) {
  const preferences = languageHeader.split(",").map((entry) => {
    const [tag, weight] = entry.trim().split(";");
    const language = tag.trim().toLowerCase().split("-")[0];
    const quality = weight === undefined ? 1 : Number(weight.trim().replace(/^q=/, ""));
    return { language, quality };
  }).filter(({ language, quality }) =>
    (language === "ar" || language === "en") && quality > 0 && quality <= 1)
    .sort((left, right) => right.quality - left.quality);
  return preferences[0]?.language === "ar" ? "ar" : "en";
}

export default getRequestConfig(async () => {
  const preferred = (await cookies()).get("NEXT_LOCALE")?.value;
  const locale = preferred === "ar" || preferred === "en"
    ? preferred
    : browserLocale((await headers()).get("accept-language") ?? "");
  return { locale, messages: locale === "ar" ? ar : en };
});
