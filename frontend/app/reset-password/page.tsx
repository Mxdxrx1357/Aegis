import ResetPasswordPage from "@/features/accounts/ResetPasswordPage";

type Props = {
  searchParams: Promise<{ uid?: string | string[]; token?: string | string[] }>;
};

export default async function Page({ searchParams }: Props) {
  const params = await searchParams;
  const uid = typeof params.uid === "string" ? params.uid : "";
  const token = typeof params.token === "string" ? params.token : "";
  return <ResetPasswordPage uid={uid} token={token} />;
}
