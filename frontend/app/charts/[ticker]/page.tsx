"use client";

import { use, useEffect } from "react";
import { useRouter } from "next/navigation";

export default function ChartsRedirect({ params }: { params: Promise<{ ticker: string }> }) {
  const { ticker } = use(params);
  const router = useRouter();
  useEffect(() => { router.replace(`/analysis/${ticker}`); }, [ticker, router]);
  return null;
}
