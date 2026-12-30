import { useMutation } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useState } from "react";
import { Link } from "react-router";
import { Logo } from "../components/Shell";
import { Button, ErrorNote, fieldErrors, Input, Plate } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";

function values(event: FormEvent<HTMLFormElement>): Record<string, string> {
  event.preventDefault();
  return Object.fromEntries(new FormData(event.currentTarget)) as Record<string, string>;
}

function Frame({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="min-h-screen lg:grid lg:grid-cols-2">
      <aside className="on-sign flex flex-col justify-between gap-8 bg-sign p-6 text-white lg:p-12">
        <Logo />
        <div className="hidden lg:block">
          <Plate number="WP CAB-1234" size="lg" />
          <p className="mt-6 max-w-md text-2xl leading-snug">
            A camera can suspect a violation. Only a police officer can turn it into a fine.
          </p>
        </div>
        <p className="hidden max-w-md text-white/80 lg:block">
          University research prototype. Vehicle records and payments are simulated.
        </p>
      </aside>
      <main className="px-6 py-10 lg:grid lg:place-items-center">
        <div className="mx-auto w-full max-w-sm">
          <h1 className="mb-6 text-3xl font-semibold">{title}</h1>
          {children}
        </div>
      </main>
    </div>
  );
}

export function SignIn() {
  const { signIn } = useAuth();
  const login = useMutation({
    mutationFn: (v: Record<string, string>) => signIn(v.email ?? "", v.password ?? ""),
  });
  const errors = fieldErrors(login.error);
  return (
    <Frame title="Sign in">
      <form noValidate className="space-y-4" onSubmit={(e) => login.mutate(values(e))}>
        <ErrorNote error={login.error} />
        <Input label="Email" name="email" type="email" autoComplete="username" error={errors.email} />
        <Input
          label="Password"
          name="password"
          type="password"
          autoComplete="current-password"
          error={errors.password}
        />
        <Button type="submit" busy={login.isPending} className="w-full">
          Sign in
        </Button>
      </form>
      <p className="mt-6">
        Vehicle owner without an account?{" "}
        <Link to="/register" className="font-semibold text-sign underline">
          Create one
        </Link>
      </p>
    </Frame>
  );
}

export function Register() {
  const { signIn } = useAuth();
  const [problem, setProblem] = useState<string>();
  const create = useMutation({
    mutationFn: async ({ phone, ...rest }: Record<string, string>) => {
      await api.post("/auth/register", { ...rest, phone: phone || null });
      await signIn(rest.email ?? "", rest.password ?? "");
    },
  });
  const errors = fieldErrors(create.error);
  return (
    <Frame title="Create an owner account">
      <form noValidate className="space-y-4" onSubmit={(e) => create.mutate(values(e))}>
        <ErrorNote error={create.error} />
        <Input label="Full name" name="full_name" autoComplete="name" error={errors.full_name} />
        <Input label="Email" name="email" type="email" autoComplete="username" error={errors.email} />
        <Input
          label="Mobile number (optional)"
          name="phone"
          type="tel"
          autoComplete="tel"
          hint="For SMS notices, for example +94771234567"
          error={errors.phone}
        />
        <Input
          label="Password"
          name="password"
          type="password"
          autoComplete="new-password"
          hint="At least 12 characters"
          error={errors.password ?? problem}
          onBlur={(e) => {
            const { length } = e.target.value;
            if (length > 0 && length < 12) setProblem("Use at least 12 characters");
          }}
          onChange={() => setProblem(undefined)}
        />
        <Button type="submit" busy={create.isPending} className="w-full">
          Create account
        </Button>
      </form>
      <p className="mt-6">
        <Link to="/" className="font-semibold text-sign underline">
          I already have an account
        </Link>
      </p>
    </Frame>
  );
}
