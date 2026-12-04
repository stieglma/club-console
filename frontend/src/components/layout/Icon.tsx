import {
  Archive,
  Building,
  Calculator,
  CalendarDays,
  ChevronRight,
  Clock,
  Contact,
  HeartHandshake,
  House,
  List,
  Menu,
  PanelLeft,
  Receipt,
  Search,
  Settings,
  Users,
  Wallet,
  X,
  type LucideIcon,
} from "lucide-react";

// Keep domain names in navigation data; Lucide owns the icon shapes.
const icons = {
  people: Users,
  archive: Archive,
  contact: Contact,
  family: House,
  list: List,
  anniversary: CalendarDays,
  wallet: Wallet,
  receipt: Receipt,
  donation: HeartHandshake,
  settings: Settings,
  tax: Calculator,
  building: Building,
  chevron: ChevronRight,
  panel: PanelLeft,
  menu: Menu,
  close: X,
  pending: Clock,
  search: Search,
} satisfies Record<string, LucideIcon>;

export type IconName = keyof typeof icons;

export function Icon({ name }: { name: IconName }) {
  const LucideIconComponent = icons[name];
  return <LucideIconComponent size={20} strokeWidth={1.6} aria-hidden="true" focusable="false" />;
}
