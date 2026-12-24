import { DEMO_TICKERS } from "@/lib/demoTickers";
import { ChartsRedirectClient } from "./ChartsRedirectClient";

export function generateStaticParams() {
  if (process.env.NEXT_PUBLIC_DEMO_MODE !== "true") return [];
  return DEMO_TICKERS.map((ticker) => ({ ticker }));
}

export default async function ChartsRedirect({
  params,
}: {
  params: Promise<{ ticker: string }>;
}) {
  const { ticker } = await params;
  return <ChartsRedirectClient ticker={ticker} />;
}
