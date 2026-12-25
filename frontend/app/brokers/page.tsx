import dynamic from "next/dynamic";

const Page = dynamic(() => import("@/features/brokers/BrokersPage"));

export default function Route() {
  return <Page />;
}
