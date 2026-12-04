import type { IconName } from "@/components/layout/Icon";

type Page = { path: string; title: string; icon: IconName; description: string };

function plannedPage(path: string, title: string, icon: IconName, description: string): Page {
  return { path, title, icon, description };
}

export const navigationGroups: { id: string; title: string; pages: Page[] }[] = [
  {
    id: "members",
    title: "Mitgliederverwaltung",
    pages: [
      plannedPage("/members", "Mitglieder", "people", "Mitglieder des Vereins verwalten."),
      plannedPage(
        "/members/former",
        "Ehemalige Mitglieder",
        "archive",
        "Ausgetretene Mitglieder und ihre bisherigen Mitgliedschaften einsehen.",
      ),
      plannedPage(
        "/contacts",
        "Kontakte",
        "contact",
        "Kontakte außerhalb der Mitgliedschaft verwalten.",
      ),
      plannedPage(
        "/families",
        "Familien",
        "family",
        "Mitglieder zu Familien zusammenfassen und ihre Zuordnung verwalten.",
      ),
    ],
  },
  {
    id: "lists",
    title: "Listen & Auswertungen",
    pages: [
      plannedPage(
        "/lists",
        "Gespeicherte Listen",
        "list",
        "Gespeicherte Mitgliederlisten und ihre Filter verwalten.",
      ),
      plannedPage(
        "/lists/anniversaries",
        "Vereinsjubiläen",
        "anniversary",
        "Mitglieder nach ihrer Vereinszugehörigkeit für Jubiläen auswerten.",
      ),
    ],
  },
  {
    id: "finance",
    title: "Finanzen",
    pages: [
      plannedPage(
        "/membership-fees",
        "Mitgliedsbeiträge",
        "wallet",
        "Mitgliedsbeiträge und Zahlungsläufe verwalten.",
      ),
      plannedPage("/invoices", "Rechnungen", "receipt", "Rechnungen des Vereins verwalten."),
      plannedPage(
        "/donation-receipts",
        "Spendenquittungen",
        "donation",
        "Spendenquittungen erstellen und verwalten.",
      ),
    ],
  },
  {
    id: "settings",
    title: "Einstellungen",
    pages: [
      plannedPage(
        "/settings/club",
        "Vereinsdaten",
        "building",
        "Grundlegende Angaben zum Verein einsehen und bearbeiten.",
      ),
      plannedPage(
        "/settings/departments-fees",
        "Sparten & Beiträge",
        "settings",
        "Sparten und Beitragsstrukturen des Vereins verwalten.",
      ),
      plannedPage(
        "/settings/tax",
        "Steuern & Spenden",
        "tax",
        "Steuerliche Angaben und Einstellungen für Spendenquittungen verwalten.",
      ),
    ],
  },
];

export function normalizePathname(pathname: string) {
  let end = pathname.length;
  while (end > 0 && pathname[end - 1] === "/") end--;
  return pathname.slice(0, end) || "/";
}

export function resolvePage(pathname: string) {
  const normalized = normalizePathname(pathname);
  const path = normalized === "/" ? "/members" : normalized;
  for (const group of navigationGroups) {
    const page = group.pages.find((entry) => entry.path === path);
    if (page) return { ...page, group: group.title, groupId: group.id };
  }
  return null;
}
