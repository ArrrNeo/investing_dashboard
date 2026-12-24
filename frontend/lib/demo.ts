/**
 * Static read-only demo showcase helpers.
 * Enabled at build time via NEXT_PUBLIC_DEMO_MODE=true.
 */
export const IS_DEMO = process.env.NEXT_PUBLIC_DEMO_MODE === "true";

export const DEMO_READONLY_TOOLTIP = "Disabled in read-only demo showcase";

export function isAuthenticated(): boolean {
  if (IS_DEMO) return true;
  return typeof window !== "undefined" && !!localStorage.getItem("token");
}
