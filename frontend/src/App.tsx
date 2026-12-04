import { useEffect, useRef, useState } from "react";
import { ApiExample } from "@/components/ApiExample";
import { Icon } from "@/components/layout/Icon";
import { AppLink, usePathname } from "@/lib/navigation";
import { navigationGroups, normalizePathname, resolvePage } from "@/lib/pages";
import "./shell.css";

export function App() {
  const pathname = usePathname();
  const page = resolvePage(pathname);
  const isApiExample = normalizePathname(pathname) === "/tools/api-example";
  const title = page?.title ?? (isApiExample ? "API-Beispiel" : "Seite nicht gefunden");
  const [collapsed, setCollapsed] = useState(false);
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
    return (
      <>
        <AppLink
          href="/"
          className="shell-brand"
          aria-label="Club Console — Mitglieder"
          onClick={() => mobileDialog.current?.close()}
        >
          <span className="shell-mark" aria-hidden="true">
            c<span>.</span>
          </span>
          <span className={iconOnly ? "sr-only" : ""}>
            club console<small>Vereinsverwaltung</small>
          </span>
        </AppLink>
        {isMobile ? (
          <button className="shell-toggle" onClick={() => mobileDialog.current?.close()}>
            <Icon name="close" />
            Menü schließen
          </button>
        ) : (
          <button
            className="shell-toggle"
            aria-expanded={!collapsed}
            aria-controls="desktop-navigation"
            aria-label={collapsed ? "Sidebar erweitern" : "Sidebar einklappen"}
            title={collapsed ? "Sidebar erweitern" : undefined}
            onClick={() => setCollapsed(!collapsed)}
          >
            <Icon name="panel" />
            {!iconOnly && <span>Menü einklappen</span>}
          </button>
        )}
        <nav id={`${prefix}-navigation`} aria-label="Hauptnavigation">
          {navigationGroups.map((group) => {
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
                        aria-label={`${entry.title} — geplant`}
                        title={iconOnly ? `${entry.title} — geplant` : undefined}
                        onClick={() => mobileDialog.current?.close()}
                      >
                        <Icon name={entry.icon} />
                        {!iconOnly && (
                          <>
                            <span className="shell-nav-label">{entry.title}</span>
                            <span className="shell-planned">Geplant</span>
                          </>
                        )}
                      </AppLink>
                    </li>
                  ))}
                </ul>
              </section>
            );
          })}
        </nav>
        <div className="shell-sidebar-note">
          {!iconOnly && (
            <>
              <span className="shell-note-dot" />
              Aufbau der Anwendung
            </>
          )}
        </div>
      </>
    );
  }

  return (
    <div className={`app-shell ${collapsed ? "shell-collapsed" : ""}`}>
      <a className="shell-skip" href="#main-content">
        Zum Inhalt springen
      </a>
      <aside className="shell-sidebar" aria-label="Seitennavigation">
        {navigation(false)}
      </aside>
      <dialog className="shell-mobile-dialog" ref={mobileDialog} aria-label="Navigationsmenü">
        {navigation(true)}
      </dialog>
      <main className="shell-main" id="main-content" tabIndex={-1} ref={main}>
        <button
          className="shell-mobile-trigger"
          aria-haspopup="dialog"
          onClick={() => mobileDialog.current?.showModal()}
        >
          <Icon name="menu" />
          Menü öffnen
        </button>
        <header className="shell-page-header">
          <p className="shell-eyebrow">
            {page?.group ?? (isApiExample ? "Technik" : "Club Console")}
          </p>
          <h1>{title}</h1>
          <p className="shell-page-description">
            {page?.description ??
              (isApiExample
                ? "Technisches Beispiel für die Verbindung zum Backend."
                : "Unter dieser Adresse gibt es keine Seite.")}
          </p>
        </header>
        {page ? (
          <section className="shell-placeholder" aria-labelledby="placeholder-title">
            <span className="shell-placeholder-icon">
              <Icon name={page.icon} />
            </span>
            <span className="shell-page-badge">
              <Icon name="pending" />
              Geplant
            </span>
            <h2 id="placeholder-title">Noch nicht implementiert</h2>
            <p>
              Diese Seite ist als Teil der Anwendungsstruktur vorgesehen. Die Funktionen für „
              {page.title}“ sind noch nicht verfügbar.
            </p>
            <p className="shell-placeholder-note">
              Hier werden noch keine Vereinsdaten angezeigt oder bearbeitet.
            </p>
          </section>
        ) : isApiExample ? (
          <ApiExample />
        ) : (
          <section className="shell-placeholder" aria-labelledby="not-found-title">
            <span className="shell-placeholder-icon">
              <Icon name="search" />
            </span>
            <h2 id="not-found-title">Seite nicht verfügbar</h2>
            <p>Prüfe die Adresse oder wähle eine Seite aus dem Menü.</p>
            <AppLink className="shell-text-link" href="/members">
              Zur Mitgliederseite
            </AppLink>
          </section>
        )}
        <footer className="shell-footer">
          <span>Club Console</span>
          <div>
            <AppLink href="/tools/api-example" aria-current={isApiExample ? "page" : undefined}>
              API-Beispiel
            </AppLink>
            <a href={`${import.meta.env.BASE_URL}third-party/THIRD_PARTY_NOTICES.txt`}>
              Third-party notices
            </a>
          </div>
        </footer>
      </main>
    </div>
  );
}
