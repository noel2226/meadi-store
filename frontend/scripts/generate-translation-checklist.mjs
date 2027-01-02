import { writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { translations } from "../src/features/storefront/translations.js";

const lines = ["# Storefront Tigrinya translation approval checklist", "",
  "The Tigrinya wording in `src/features/storefront/translations.js` comes from the user-supplied static translation draft and `missing_tigrinya_translations.txt`. It is displayed for review, not approved final copy.",
  "Review and correct each draft row before launch. `ti: null` means the draft has no translation; the site shows English alone for that key.", ""];
for (const [section, entries] of Object.entries(translations)) {
  lines.push(`## ${section}`, "", "| Key | English wording | Tigrinya draft | Review status |", "| --- | --- | --- | --- |",
    ...Object.entries(entries).map(([key, value]) => `| \`${key}\` | ${value.en.replaceAll("|", "\\|")} | ${value.ti?.replaceAll("|", "\\|") || "—"} | ${value.ti ? "Needs review" : "Missing from draft"} |`), "");
}
lines.push("## Dynamic catalog content", "",
  "- [ ] Confirm the `title_ti`, `author_ti`, and `description_ti` supplied for each published book.",
  "- [ ] Approve display translations for category names stored in `Book.category`; the API currently supplies a single category string.",
  "- [ ] Review configured announcement text and contact/social details before publishing.",
  "- [ ] Publish actual privacy and terms content before launch; the current pages state that those documents are not yet published.",
  "");
await writeFile(fileURLToPath(new URL("../TRANSLATION_CHECKLIST.md", import.meta.url)), lines.join("\n"), "utf8");
