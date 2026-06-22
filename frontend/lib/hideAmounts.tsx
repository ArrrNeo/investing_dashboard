"use client";

import { createContext, useContext, useState } from "react";

const Ctx = createContext<{ hide: boolean; toggle: () => void }>({ hide: false, toggle: () => {} });

export function HideAmountsProvider({ children }: { children: React.ReactNode }) {
  const [hide, setHide] = useState<boolean>(() => {
    try { return localStorage.getItem("hide_amounts") === "1"; } catch { return false; }
  });

  function toggle() {
    setHide(prev => {
      const next = !prev;
      try { localStorage.setItem("hide_amounts", next ? "1" : "0"); } catch {}
      return next;
    });
  }

  return <Ctx.Provider value={{ hide, toggle }}>{children}</Ctx.Provider>;
}

export function useHideAmounts() {
  return useContext(Ctx);
}

export const HIDDEN = "••••";
