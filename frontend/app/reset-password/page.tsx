"use client";

import { useEffect, useState } from "react";

import ResetPasswordPage from "@/features/accounts/ResetPasswordPage";

export default function Page() {
  const [uid, setUid] = useState("");
  const [token, setToken] = useState("");
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    setUid(params.get("uid") ?? "");
    setToken(params.get("token") ?? "");
    setReady(true);
  }, []);

  if (!ready) {
    return null;
  }
  return <ResetPasswordPage uid={uid} token={token} />;
}