import { useEffect, useRef, useState } from "react";
import type { SessionResponse } from "@/api/generated/types.gen";
import { accountApi } from "@/api/accounts";
import { Administration } from "@/components/Administration";
import { Authentication, PersonalSecurity } from "@/components/Authentication";
import { ApiExample } from "@/components/ApiExample";
import { errorText, t } from "@/lib/i18n";
import { Icon, type IconName } from "@/components/layout/Icon";
import { AppLink, usePathname } from "@/lib/navigation";
import { navigationGroups, normalizePathname, resolvePage } from "@/lib/pages";
import { ClubBrand } from "@/components/layout/ClubBrand";
import "./shell.css";

export function App() {
  return (
    <Authentication>
      {(session, refresh) => <Shell session={session} refresh={refresh} />}
    </Authentication>
  );
}

function Shell({ session, refresh }: { session: SessionResponse; refresh: () => Promise<void> }) {
  const pathname = usePathname();
  const home = pathname === "/" || pathname === "/setup";
  const administration =
    pathname === "/users"
      ? "accounts"
      : pathname === "/access"
        ? "groups"
        : pathname === "/audit"
          ? "audit"
          : null;
  const security = pathname === "/security";
  const canView = (group: string) =>
    (session.permissions ?? []).includes(
      group === "finance"
        ? "finance.read"
        : group === "settings"
          ? "club_settings.read"
          : "members.read",
    );
  const page = home ? null : resolvePage(pathname);
  const isApiExample = normalizePathname(pathname) === "/tools/api-example";
  const title = home
    ? t("home.title")
    : administration
      ? t(`admin.${administration}`)
      : security
        ? t("auth.personal")
        : (page?.title ?? (isApiExample ? t("shell.api") : t("shell.notFound")));
  const [collapsed, setCollapsed] = useState(false);
  const [message, setMessage] = useState("");
  const [closedGroups, setClosedGroups] = useState<string[]>(() =>
    page?.groupId === "settings" ? [] : ["settings"],
  );
  const mobileDialog = useRef<HTMLDialogElement>(null);
  const main = useRef<HTMLElement>(null);
  const previousPath = useRef(pathname);

  useEffect(() => {
    document.title = `${title} · Club Console`;
    if (previousPath.current !== pathname) {
      main.current?.focus();
      previousPath.current = pathname;
    }
  }, [pathname, title]);

  const activeGroup = page?.groupId;
  useEffect(() => {
    if (activeGroup) setClosedGroups((groups) => groups.filter((group) => group !== activeGroup));
  }, [activeGroup, pathname]);

  useEffect(() => {
    const desktop = window.matchMedia("(min-width: 769px)");
    const closeOnDesktop = () => {
      if (desktop.matches) mobileDialog.current?.close();
    };
    desktop.addEventListener("change", closeOnDesktop);
    return () => desktop.removeEventListener("change", closeOnDesktop);
  }, []);

  function toggleGroup(id: string) {
    setClosedGroups((groups) =>
      groups.includes(id) ? groups.filter((group) => group !== id) : [...groups, id],
    );
  }

  function navigation(isMobile: boolean) {
    const iconOnly = collapsed && !isMobile;
    const prefix = isMobile ? "mobile" : "desktop";
    const link = (href: string, label: string, icon: IconName) => (
      <li>
        <AppLink
          className="shell-nav-link"
          href={href}
          title={iconOnly ? label : undefined}
          aria-current={pathname === href ? "page" : undefined}
          onClick={() => mobileDialog.current?.close()}
        >
          <Icon name={icon} />
          <span className={iconOnly ? "sr-only" : "shell-nav-label"}>{label}</span>
        </AppLink>
      </li>
    );
    return (
      <>
        <AppLink
          href="/"
          className="shell-brand"
          aria-label="Club Console"
          onClick={() => mobileDialog.current?.close()}
        >
          <ClubBrand iconOnly={iconOnly} />
        </AppLink>
        {isMobile ? (
          <button className="shell-toggle" onClick={() => mobileDialog.current?.close()}>
            <Icon name="close" />
            {t("shell.closeMenu")}
          </button>
        ) : (
          <button
            className="shell-toggle"
            aria-expanded={!collapsed}
            aria-controls="desktop-navigation"
            aria-label={collapsed ? t("shell.expand") : t("shell.collapse")}
            title={collapsed ? t("shell.expand") : undefined}
            onClick={() => setCollapsed(!collapsed)}
          >
            <Icon name="panel" />
            {!iconOnly && <span>{t("shell.collapseMenu")}</span>}
          </button>
        )}
        <nav id={`${prefix}-navigation`} aria-label={t("shell.navigation")}>
          {navigationGroups
            .filter((group) => canView(group.id))
            .map((group) => {
              const expanded = iconOnly || !closedGroups.includes(group.id);
              return (
                <section className="shell-nav-group" key={group.id} aria-label={group.title}>
                  {!iconOnly && (
                    <button
                      className="shell-group-toggle"
                      aria-expanded={expanded}
                      aria-controls={`${prefix}-${group.id}`}
                      onClick={() => toggleGroup(group.id)}
                    >
                      {group.title}
                      <span className={expanded ? "shell-chevron-open" : ""}>
                        <Icon name="chevron" />
                      </span>
                    </button>
                  )}
                  <ul id={`${prefix}-${group.id}`} hidden={!expanded}>
                    {group.pages.map((entry) => (
                      <li key={entry.path}>
                        <AppLink
                          href={entry.path}
                          className="shell-nav-link"
                          aria-current={page?.path === entry.path ? "page" : undefined}
                          aria-label={`${entry.title} — ${t("shell.plannedSuffix")}`}
                          title={
                            iconOnly ? `${entry.title} — ${t("shell.plannedSuffix")}` : undefined
                          }
                          onClick={() => mobileDialog.current?.close()}
                        >
                          <Icon name={entry.icon} />
                          {!iconOnly && (
                            <>
                              <span className="shell-nav-label">{entry.title}</span>
                              <span className="shell-planned">{t("shell.planned")}</span>
                            </>
                          )}
                        </AppLink>
                      </li>
                    ))}
                  </ul>
                </section>
              );
            })}
          <ul>
            {link("/", t("home.title"), "family")}
            {link("/security", t("auth.personal"), "settings")}
            {(session.permissions ?? []).includes("users.read") &&
              link("/users", t("admin.accounts"), "people")}
            {(session.technical_admin || (session.permissions ?? []).includes("access.read")) &&
              link("/access", t("admin.groups"), "contact")}
            {session.technical_admin && link("/audit", t("admin.audit"), "list")}
            <li>
              <button
                className="shell-nav-link"
                onClick={() =>
                  void accountApi
                    .logout()
                    .then(refresh)
                    .catch((error: unknown) => setMessage(errorText(error)))
                }
              >
                <Icon name="close" />
                <span className={iconOnly ? "sr-only" : "shell-nav-label"}>{t("auth.logout")}</span>
              </button>
            </li>
          </ul>
        </nav>
        <div className="shell-sidebar-note">
          {!iconOnly && (
            <>
              <span className="shell-note-dot" />
              {t("shell.construction")}
            </>
          )}
        </div>
      </>
    );
  }

  return (
    <div className={`app-shell ${collapsed ? "shell-collapsed" : ""}`}>
      <a className="shell-skip" href="#main-content">
        {t("shell.skip")}
      </a>
      <aside className="shell-sidebar" aria-label={t("shell.sidebar")}>
        {navigation(false)}
      </aside>
      <dialog className="shell-mobile-dialog" ref={mobileDialog} aria-label={t("shell.menu")}>
        {navigation(true)}
      </dialog>
      <main className="shell-main" id="main-content" tabIndex={-1} ref={main}>
        <button
          className="shell-mobile-trigger"
          aria-haspopup="dialog"
          onClick={() => mobileDialog.current?.showModal()}
        >
          <Icon name="menu" />
          {t("shell.openMenu")}
        </button>
        <header className="shell-page-header">
          <p className="shell-eyebrow">
            {page?.group ?? (isApiExample ? t("shell.technology") : "Club Console")}
          </p>
          <h1>{title}</h1>
          <p className="shell-page-description">
            {home
              ? t("home.description")
              : administration || security
                ? ""
                : (page?.description ??
                  (isApiExample ? t("shell.apiDescription") : t("shell.missingDescription")))}
          </p>
        </header>
        {message && <p role="alert">{message}</p>}
        {administration ? (
          <Administration
            key={administration}
            section={administration}
            session={session}
            refresh={refresh}
          />
        ) : security ? (
          <PersonalSecurity session={session} refresh={refresh} />
        ) : home ? (
          <section className="security-card">
            <p>{session.email}</p>
          </section>
        ) : page && !canView(page.groupId) ? (
          <p role="alert">{t("error.forbidden")}</p>
        ) : page ? (
          <section className="shell-placeholder" aria-labelledby="placeholder-title">
            <span className="shell-placeholder-icon">
              <Icon name={page.icon} />
            </span>
            <span className="shell-page-badge">
              <Icon name="pending" />
              {t("shell.planned")}
            </span>
            <h2 id="placeholder-title">{t("shell.unimplemented")}</h2>
            <p>{t("shell.placeholder")}</p>
            <p className="shell-placeholder-note">{t("shell.noData")}</p>
          </section>
        ) : isApiExample ? (
          <ApiExample />
        ) : (
          <section className="shell-placeholder" aria-labelledby="not-found-title">
            <span className="shell-placeholder-icon">
              <Icon name="search" />
            </span>
            <h2 id="not-found-title">{t("shell.unavailable")}</h2>
            <p>{t("shell.checkAddress")}</p>
            <AppLink className="shell-text-link" href="/">
              {t("home.title")}
            </AppLink>
          </section>
        )}
        <footer className="shell-footer">
          <span>Club Console</span>
          <div>
            <AppLink href="/tools/api-example" aria-current={isApiExample ? "page" : undefined}>
              {t("shell.api")}
            </AppLink>
            <a href={`${import.meta.env.BASE_URL}third-party/THIRD_PARTY_NOTICES.txt`}>
              {t("shell.notices")}
            </a>
          </div>
        </footer>
      </main>
    </div>
  );
}
