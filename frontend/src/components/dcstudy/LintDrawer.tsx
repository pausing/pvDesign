import type { LintItem } from "../../types/dcStudy";
import { useI18n } from "../../lib/i18n";

export function LintDrawer({ items }: { items: LintItem[] }) {
  const { t } = useI18n();
  const fail = items.filter((i) => i.severity === "fail").length;
  const warn = items.filter((i) => i.severity === "warn").length;
  const info = items.filter((i) => i.severity === "info").length;
  return (
    <aside className="flex w-full flex-col border-l border-line bg-panel lg:w-80">
      <div className="border-b border-line px-3 py-2 text-[12px] text-muted">
        {t("lint")} · ✖ {fail} ⚠ {warn} ℹ {info}
      </div>
      <ul className="max-h-[50vh] overflow-auto p-2 text-[12px] lg:max-h-none lg:flex-1">
        {items.map((item, idx) => (
          <li key={`${item.code}-${idx}`} className="mb-2 rounded-md border border-line p-2">
            <div className="flex items-center gap-2">
              <span
                className={
                  item.severity === "fail" ? "text-danger" : item.severity === "warn" ? "text-warn" : "text-muted"
                }
              >
                {item.code}
              </span>
              {item.verified === false ? (
                <span className="rounded bg-amber/20 px-1 text-[10px] uppercase text-amber">{t("verify")}</span>
              ) : null}
            </div>
            <p className="mt-1 text-text">{item.message_es}</p>
          </li>
        ))}
      </ul>
    </aside>
  );
}
