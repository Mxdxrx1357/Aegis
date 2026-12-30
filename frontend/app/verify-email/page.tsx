"use client";

import Page from "@/components/Page";
import Link from "next/link";
import { useEffect, useState } from "react";

import { verifyEmail } from "@/features/strategies/api";
import { errorMessage } from "@/lib/api";

export default function VerifyEmailPage() {
  const [status, setStatus] = useState<"working" | "done" | "failed">("working");
  const [message, setMessage] = useState("Verifying your email address…");

  useEffect(() => {
    const token = new URLSearchParams(window.location.search).get("token") ?? "";
    if (!token) {
      setStatus("failed");
      setMessage("The verification link has no token.");
      return;
    }
    verifyEmail(token)
      .then(() => {
        setStatus("done");
        setMessage("Your email address is verified. You can now sign in.");
      })
      .catch((error) => {
        setStatus("failed");
        setMessage(errorMessage(error));
      });
  }, []);

  return (
    <Page>
      <section className="card auth-card">
        <h2>Email verification</h2>
        <p role="status" className={status === "failed" ? "error" : "muted"}>
          {message}
        </p>
        <p>
          <Link href="/">Back to sign in</Link>
        </p>
      </section>
    </Page>
  );
}
