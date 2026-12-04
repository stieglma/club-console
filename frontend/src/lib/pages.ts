import type { IconName } from "@/components/layout/Icon";

type Page = { path: string; title: string; icon: IconName; description: string };
export const navigationGroups: { id: string; title: string; pages: Page[] }[] = [
  {
    id: "members",
    title: "Mitgliederverwaltung",
    pages: [
      {
        path: "/members",
        title: "Mitglieder",
        icon: "people",
        description: "Mitglieder des Vereins verwalten.",
      },
      {
        path: "/members/former",
        title: "Ehemalige Mitglieder",
        icon: "archive",
        description: "Ausgetretene Mitglieder und ihre bisherigen Mitgliedschaften einsehen.",
      },
      {
        path: "/contacts",
        title: "Kontakte",
        icon: "contact",
        description: "Kontakte außerhalb der Mitgliedschaft verwalten.",
      },
      {
        path: "/families",
        title: "Familien",
        icon: "family",
        description: "Mitglieder zu Familien zusammenfassen und ihre Zuordnung verwalten.",
      },
    ],
  },
  {
    id: "lists",
    title: "Listen & Auswertungen",
    pages: [
      {
        path: "/lists",
        title: "Gespeicherte Listen",
        icon: "list",
        description: "Gespeicherte Mitgliederlisten und ihre Filter verwalten.",
      },
      {
        path: "/lists/anniversaries",
        title: "Vereinsjubiläen",
        icon: "anniversary",
        description: "Mitglieder nach ihrer Vereinszugehörigkeit für Jubiläen auswerten.",
      },
    ],
  },
  {
    id: "finance",
    title: "Finanzen",
    pages: [
      {
        path: "/membership-fees",
        title: "Mitgliedsbeiträge",
        icon: "wallet",
        description: "Mitgliedsbeiträge und Zahlungsläufe verwalten.",
      },
      {
        path: "/invoices",
        title: "Rechnungen",
        icon: "receipt",
        description: "Rechnungen des Vereins verwalten.",
      },
      {
        path: "/donation-receipts",
        title: "Spendenquittungen",
        icon: "donation",
        description: "Spendenquittungen erstellen und verwalten.",
      },
    ],
  },
  {
    id: "settings",
    title: "Einstellungen",
    pages: [
      {
        path: "/settings/club",
        title: "Vereinsdaten",
        icon: "building",
        description: "Grundlegende Angaben zum Verein einsehen und bearbeiten.",
      },
      {
        path: "/settings/departments-fees",
        title: "Sparten & Beiträge",
        icon: "settings",
        description: "Sparten und Beitragsstrukturen des Vereins verwalten.",
      },
      {
        path: "/settings/tax",
        title: "Steuern & Spenden",
        icon: "tax",
        description: "Steuerliche Angaben und Einstellungen für Spendenquittungen verwalten.",
      },
    ],
  },
];

export function resolvePage(pathname: string) {
  const normalized = pathname.replace(/\/+$/, "") || "/";
  const path = normalized === "/" ? "/members" : normalized;
  for (const group of navigationGroups) {
    const page = group.pages.find((entry) => entry.path === path);
    if (page) return { ...page, group: group.title, groupId: group.id };
  }
  return null;
}
