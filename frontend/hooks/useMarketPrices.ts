"use client";

import { useEffect, useState } from "react";

export type MarketPrice = {
  symbol: string;
  price: string | null;
};

export function marketPricesStreamUrl(symbols: string[]): string {
  const query = encodeURIComponent(symbols.join(","));
  return `/api/v1/markets/prices/stream/?symbols=${query}`;
}

/**
 * Subscribe to the live market price stream. Returns the latest price text
 * keyed by upper-case symbol.
 */
export function useMarketPrices(symbols: string[]): Record<string, string | null> {
  const [prices, setPrices] = useState<Record<string, string | null>>({});
  const key = symbols.map((symbol) => symbol.toUpperCase()).join(",");

  useEffect(() => {
    if (!key) {
      setPrices({});
      return;
    }
    const source = new EventSource(marketPricesStreamUrl(key.split(",")));
    const handleSnapshot = (event: MessageEvent<string>) => {
      try {
        const payload = JSON.parse(event.data) as { prices?: MarketPrice[] };
        const next: Record<string, string | null> = {};
        for (const row of payload.prices || []) {
          next[row.symbol] = row.price;
        }
        setPrices(next);
      } catch {
        // Ignore malformed stream events.
      }
    };
    source.addEventListener("snapshot", handleSnapshot as EventListener);
    return () => {
      source.removeEventListener("snapshot", handleSnapshot as EventListener);
      source.close();
    };
  }, [key]);

  return prices;
}
