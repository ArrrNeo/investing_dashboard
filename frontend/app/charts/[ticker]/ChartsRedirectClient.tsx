"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

export function ChartsRedirectClient({ ticker }: { ticker: string }) {
  const router = useRouter();
  useEffect(() => {
    router.replace(`/analysis/${ticker}`);
  }, [ticker, router]);
  return null;
}
