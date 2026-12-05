import { t } from "@/lib/i18n";

export function ClubBrand({ iconOnly = false }: { iconOnly?: boolean }) {
  return (
    <>
      <span className="shell-mark" aria-hidden="true">
        c<span>.</span>
      </span>
      <span className={iconOnly ? "sr-only" : ""}>
        club console<small>{t("shell.clubManagement")}</small>
      </span>
    </>
  );
}
