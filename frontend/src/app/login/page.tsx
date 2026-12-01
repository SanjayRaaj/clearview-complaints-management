"use client";

import { Button, Dropdown, InlineNotification, TextInput } from "@carbon/react";
import { useRouter } from "next/navigation";
import { useState, type FormEvent, type ReactNode } from "react";

import { ROLES, SUBJECT_RE } from "@/lib/bff";

export default function LoginPage(): ReactNode {
  const router = useRouter();
  const [subject, setSubject] = useState("demo.reviewer");
  const [role, setRole] = useState<string>("analyst");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const valid = SUBJECT_RE.test(subject);

  async function submit(e: FormEvent): Promise<void> {
    e.preventDefault();
    if (!valid) return;
    setBusy(true);
    setError(null);
    try {
      const res = await fetch("/api/session", {
        method: "POST",
        headers: { "content-type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({ subject, role }),
      });
      if (!res.ok) {
        setError("Sign-in failed. Check that the demo API is running with demo sign-in enabled.");
        return;
      }
      router.push("/");
      router.refresh();
    } catch {
      setError("Sign-in failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="page login-page">
      <div className="demo-banner" role="note" style={{ marginBottom: "1rem" }}>
        DEMO sign-in. This is not authentication: choose a role to see what that role may do.
      </div>
      <h1>Clearview Workbench</h1>
      <form className="stack" onSubmit={(e) => void submit(e)} noValidate>
        <TextInput
          id="subject"
          labelText="Demo user name"
          helperText="3 to 40 characters: lower-case letters, digits, dot, dash, underscore."
          value={subject}
          invalid={!valid}
          invalidText="Use 3 to 40 characters: a-z, 0-9, dot, dash, underscore."
          onChange={(e) => setSubject(e.target.value)}
        />
        <Dropdown
          id="role"
          titleText="Role"
          label="Role"
          items={[...ROLES]}
          selectedItem={role}
          itemToString={(item: string | null) => item ?? ""}
          onChange={({ selectedItem }: { selectedItem?: string | null }) => setRole(selectedItem ?? "analyst")}
        />
        <p className="tile-note">
          Analyst, lead and manager can record decisions (the role is stored; delegated authority is not
          enforced, DR-14). Supervisor is read-only.
        </p>
        {error ? <InlineNotification kind="error" title="Error" subtitle={error} hideCloseButton /> : null}
        <Button type="submit" disabled={!valid || busy}>
          Sign in
        </Button>
      </form>
    </div>
  );
}
