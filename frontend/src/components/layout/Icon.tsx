export type IconName =
  | "people"
  | "archive"
  | "contact"
  | "family"
  | "list"
  | "anniversary"
  | "wallet"
  | "receipt"
  | "donation"
  | "settings"
  | "tax"
  | "building"
  | "chevron"
  | "panel"
  | "menu"
  | "close"
  | "pending"
  | "search";

const paths: Record<IconName, string> = {
  people:
    "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2 M16 3a4 4 0 0 1 0 8 M22 21v-2a4 4 0 0 0-3-3.87 M13 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0",
  archive: "M3 3h18v5H3z M5 8v13h14V8 M10 12h4",
  contact: "M5 3h15v18H5z M2 7h3 M2 12h3 M2 17h3 M10 8h5 M10 12h5 M10 16h3",
  family:
    "M8 8a3 3 0 1 0 0-6 3 3 0 0 0 0 6 M16 8a3 3 0 1 0 0-6 3 3 0 0 0 0 6 M2 20v-6a4 4 0 0 1 6-3 M22 20v-6a4 4 0 0 0-6-3 M8 22v-4a4 4 0 0 1 8 0v4",
  list: "M9 5h12 M9 12h12 M9 19h12 M3 5h1 M3 12h1 M3 19h1",
  anniversary: "M4 5h16v16H4z M8 2v6 M16 2v6 M4 10h16 M9 15h6 M12 12v6",
  wallet: "M3 5h17v16H3z M3 5V3h14 M15 11h7v5h-7z",
  receipt: "M5 2l3 2 4-2 4 2 3-2v20l-3-2-4 2-4-2-3 2z M9 8h6 M9 12h6 M9 16h3",
  donation: "M12 20 3 11a5 5 0 0 1 9-6 5 5 0 0 1 9 6z",
  settings:
    "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8 M9 2h6l1 4 4 1 2 5-2 5-4 1-1 4H9l-1-4-4-1-2-5 2-5 4-1z",
  tax: "M5 2h14v20H5z M8 6h8 M8 10h2 M14 10h2 M8 14h2 M14 14h2 M8 18h2 M14 18h2",
  building: "M3 21h18 M5 21V7l7-4 7 4v14 M9 10h1 M14 10h1 M9 14h1 M14 14h1 M10 21v-3h4v3",
  chevron: "m9 5 7 7-7 7",
  panel: "M3 3h18v18H3z M9 3v18 M15 9l-3 3 3 3",
  menu: "M3 6h18 M3 12h18 M3 18h18",
  close: "m6 6 12 12 M6 18 18 6",
  pending: "M12 8v4l3 2 M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0",
  search: "M21 21l-5-5 M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0",
};

export function Icon({ name }: { name: IconName }) {
  return (
    <svg
      width="20"
      height="20"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={paths[name]} />
    </svg>
  );
}
