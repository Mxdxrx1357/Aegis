import dynamic from "next/dynamic";

const Page = dynamic(() => import("@/features/backtesting/BacktestsPage"));

export default function Route() {
  return <Page />;
}
