import dynamic from "next/dynamic";

const Page = dynamic(() => import("@/features/paper/PaperPage"));

export default function Route() {
  return <Page />;
}
