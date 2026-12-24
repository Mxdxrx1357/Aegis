"use client";

import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import { errorMessage } from "@/lib/api";
import { getMe, login, loginGoogle, loginTwoFactor, logout, signup } from "@/features/strategies/api";
import type { User } from "@/features/strategies/types";

export type Session = {
  user: User | null;
  checking: boolean;
  email: string;
  setEmail: (value: string) => void;
  password: string;
  setPassword: (value: string) => void;
  fullName: string;
  setFullName: (value: string) => void;
  authError: string | null;
  busy: string | null;
  twoFactorChallenge: string | null;
  twoFactorCode: string;
  setTwoFactorCode: (value: string) => void;
  handleLogin: (event: FormEvent<HTMLFormElement>) => Promise<void>;
  handleTwoFactorLogin: (event: FormEvent<HTMLFormElement>) => Promise<void>;
  handleSignup: (event: FormEvent<HTMLFormElement>) => Promise<void>;
  handleGoogleLogin: (idToken: string, workspaceSlug: string) => Promise<void>;
  handleLogout: () => Promise<void>;
};

function continueToPendingInvite() {
  if (typeof window === "undefined") return;
  const token = window.sessionStorage.getItem("aegisPendingInviteToken");
  if (!token) return;
  window.sessionStorage.removeItem("aegisPendingInviteToken");
  window.location.assign(`/accept-invite?token=${encodeURIComponent(token)}`);
}

export function useSession(): Session {
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(true);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [twoFactorChallenge, setTwoFactorChallenge] = useState<string | null>(null);
  const [twoFactorCode, setTwoFactorCode] = useState("");

  useEffect(() => {
    let active = true;
    getMe()
      .then((me) => {
        if (active) setUser(me);
      })
      .catch(() => {
        if (active) setUser(null);
      })
      .finally(() => {
        if (active) setChecking(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleLogin(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy("login");
    setAuthError(null);
    try {
      const result = await login(email, password);
      if ("two_factor_required" in result) {
        setTwoFactorChallenge(result.challenge);
        setTwoFactorCode("");
        return;
      }
      setUser(result);
      setPassword("");
      continueToPendingInvite();
    } catch (error) {
      setAuthError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleTwoFactorLogin(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!twoFactorChallenge) return;
    setBusy("login");
    setAuthError(null);
    try {
      const me = await loginTwoFactor(twoFactorChallenge, twoFactorCode.trim());
      setUser(me);
      setPassword("");
      setTwoFactorChallenge(null);
      setTwoFactorCode("");
      continueToPendingInvite();
    } catch (error) {
      setAuthError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleGoogleLogin(idToken: string, workspaceSlug: string) {
    setBusy("google");
    setAuthError(null);
    try {
      const me = await loginGoogle(idToken, workspaceSlug);
      setUser(me);
      continueToPendingInvite();
    } catch (error) {
      setAuthError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleSignup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy("signup");
    setAuthError(null);
    try {
      const me = await signup(email, password, fullName);
      setUser(me);
      setPassword("");
      continueToPendingInvite();
    } catch (error) {
      setAuthError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function handleLogout() {
    setBusy("logout");
    try {
      await logout();
    } catch {
      // Treat an expired session as signed out.
    } finally {
      setUser(null);
      setBusy(null);
    }
  }

  return {
    user,
    checking,
    email,
    setEmail,
    password,
    setPassword,
    fullName,
    setFullName,
    authError,
    busy,
    twoFactorChallenge,
    twoFactorCode,
    setTwoFactorCode,
    handleLogin,
    handleTwoFactorLogin,
    handleSignup,
    handleGoogleLogin,
    handleLogout,
  };
}
