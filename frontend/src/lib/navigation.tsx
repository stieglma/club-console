import { useSyncExternalStore, type ComponentProps } from "react";

function subscribe(callback: () => void) {
  window.addEventListener("popstate", callback);
  return () => window.removeEventListener("popstate", callback);
}

// A small fixed route map needs only History API navigation, not a routing dependency.
// Real hrefs preserve direct navigation, refresh and open-in-new-tab behavior.
export function usePathname() {
  return useSyncExternalStore(subscribe, () => window.location.pathname);
}

export function AppLink({ href, onClick, ...props }: ComponentProps<"a"> & { href: string }) {
  return (
    <a
      {...props}
      href={href}
      onClick={(event) => {
        onClick?.(event);
        if (
          event.defaultPrevented ||
          event.button !== 0 ||
          event.metaKey ||
          event.ctrlKey ||
          event.shiftKey ||
          event.altKey ||
          props.target ||
          props.download !== undefined ||
          !href
        )
          return;
        const url = new URL(href, window.location.href);
        if (url.origin !== window.location.origin || url.hash) return;
        event.preventDefault();
        if (url.href !== window.location.href) {
          window.history.pushState(null, "", url);
          window.dispatchEvent(new PopStateEvent("popstate"));
          window.scrollTo?.(0, 0);
        }
      }}
    />
  );
}
