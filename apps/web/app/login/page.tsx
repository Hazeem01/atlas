"use client";

import type { FormEvent } from "react";
import { useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";

import { AppShell } from "@/components/AppShell";
import { AtlasApiError, login } from "@/lib/api";
import { FRAMING_AUTH } from "@/lib/framing";
import styles from "../auth.module.css";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setPending(true);
    try {
      await login({ email, password });
      router.push("/");
      router.refresh();
    } catch (err) {
      if (err instanceof AtlasApiError) {
        setError(err.message);
      } else {
        setError("Sign-in failed. Try again.");
      }
    } finally {
      setPending(false);
    }
  }

  return (
    <AppShell showNav={false} framing={FRAMING_AUTH} narrow>
      <h1 className={styles.headline}>Sign in</h1>
      <p className={styles.support}>
        Access your private Atlas workspace. Atlas is informational only and
        does not require a broker connection.
      </p>

      <form className={styles.form} onSubmit={onSubmit} noValidate>
        <label className={styles.label} htmlFor="email">
          Email
        </label>
        <input
          id="email"
          className={styles.input}
          type="email"
          name="email"
          autoComplete="email"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />

        <label className={styles.label} htmlFor="password">
          Password
        </label>
        <input
          id="password"
          className={styles.input}
          type="password"
          name="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />

        {error ? (
          <p className={styles.error} role="alert">
            {error}
          </p>
        ) : null}

        <button className={styles.submit} type="submit" disabled={pending}>
          {pending ? "Signing in…" : "Sign in"}
        </button>
      </form>

      <p className={styles.switch}>
        Need an account? <Link href="/register">Register</Link>
      </p>
    </AppShell>
  );
}
