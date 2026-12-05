import type { IconName } from "@/components/layout/Icon";
import { t } from "./i18n";

type Page = { path: string; title: string; icon: IconName; description: string };
type PageId =
  | "members"
  | "former"
  | "contacts"
  | "families"
  | "lists"
  | "anniversaries"
  | "fees"
  | "invoices"
  | "donations"
  | "club"
  | "departments"
  | "tax";
function plannedPage(path: string, id: PageId, icon: IconName): Page {
  return { path, title: t(`page.${id}.title`), icon, description: t(`page.${id}.description`) };
}
export const navigationGroups: { id: string; title: string; pages: Page[] }[] = [
  {
    id: "members",
    title: t("nav.members"),
    pages: [
      plannedPage("/members", "members", "people"),
      plannedPage("/members/former", "former", "archive"),
      plannedPage("/contacts", "contacts", "contact"),
      plannedPage("/families", "families", "family"),
    ],
  },
  {
    id: "lists",
    title: t("nav.lists"),
    pages: [
      plannedPage("/lists", "lists", "list"),
      plannedPage("/lists/anniversaries", "anniversaries", "anniversary"),
    ],
  },
  {
    id: "finance",
    title: t("nav.finance"),
    pages: [
      plannedPage("/membership-fees", "fees", "wallet"),
      plannedPage("/invoices", "invoices", "receipt"),
      plannedPage("/donation-receipts", "donations", "donation"),
    ],
  },
  {
    id: "settings",
    title: t("nav.settings"),
    pages: [
      plannedPage("/settings/club", "club", "building"),
      plannedPage("/settings/departments-fees", "departments", "settings"),
      plannedPage("/settings/tax", "tax", "tax"),
    ],
  },
];
export function normalizePathname(pathname: string) {
  let end = pathname.length;
  while (end > 0 && pathname[end - 1] === "/") end--;
  return pathname.slice(0, end) || "/";
}
export function resolvePage(pathname: string) {
  const path = normalizePathname(pathname);
  for (const group of navigationGroups) {
    const page = group.pages.find((entry) => entry.path === path);
    if (page) return { ...page, group: group.title, groupId: group.id };
  }
  return null;
}
