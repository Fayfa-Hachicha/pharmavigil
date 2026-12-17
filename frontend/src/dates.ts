/** « 2026-11-20 » ou « 2026-11-20T10:40:04 » → « 20 novembre 2026 » ; toute autre forme est rendue telle quelle. */
export function dateLongue(iso: string | null | undefined): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso ?? "");
  if (!m) return iso ?? "date inconnue";
  return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])).toLocaleDateString("fr-FR", {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}

/** « 2026-11-20T10:40:04 » → « 10 h 40 ». */
export function heure(iso: string | null | undefined): string {
  const m = /T(\d{2}):(\d{2})/.exec(iso ?? "");
  return m ? `${Number(m[1])} h ${m[2]}` : "";
}
