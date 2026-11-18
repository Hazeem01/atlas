"use client";

import type { FormEvent } from "react";
import { useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";

import { AppShell } from "@/components/AppShell";
import { AtlasApiError, register } from "@/lib/api";
import { FRAMING_AUTH } from "@/lib/framing";
import styles from "../auth.module.css";

export default function RegisterPage() {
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
      await register({ email, password });
      router.push("/");
      router.refresh();
    } catch (err) {
      if (err instanceof AtlasApiError) {
        setError(err.message);
      } else {
        setError("Registration failed. Try again.");
      }
    } finally {
      setPending(false);
    }
  }

  return (
    <AppShell showNav={false} framing={FRAMING_AUTH} narrow>
      <h1 className={styles.headline}>Create an account</h1>
      <p className={styles.support}>
        Register with email and password to keep your research workspace
        private. Atlas is informational only and does not claim certainty about
        future market movements.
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
          Password (minimum 8 characters)
        </label>
        <input
          id="password"
          className={styles.input}
          type="password"
          name="password"
          autoComplete="new-password"
          required
          minLength={8}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />

        {error ? (
          <p className={styles.error} role="alert">
            {error}
          </p>
        ) : null}

        <button className={styles.submit} type="submit" disabled={pending}>
          {pending ? "Creating account…" : "Register"}
        </button>
      </form>

      <p className={styles.switch}>
        Already have an account? <Link href="/login">Sign in</Link>
      </p>
    </AppShell>
  );
}
