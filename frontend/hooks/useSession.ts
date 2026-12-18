"use client";

import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import { errorMessage } from "@/lib/api";
import { getMe, login, logout, signup } from "@/features/strategies/api";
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
  handleLogin: (event: FormEvent<HTMLFormElement>) => Promise<void>;
  handleSignup: (event: FormEvent<HTMLFormElement>) => Promise<void>;
  handleLogout: () => Promise<void>;
};

export function useSession(): Session {
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(true);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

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
      const me = await login(email, password);
      setUser(me);
      setPassword("");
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
    handleLogin,
    handleSignup,
    handleLogout,
  };
}
