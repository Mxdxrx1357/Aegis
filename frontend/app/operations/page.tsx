import dynamic from "next/dynamic";

const Page = dynamic(() => import("@/features/operations/OperationsPage"));

export default function Route() {
  return <Page />;
}
