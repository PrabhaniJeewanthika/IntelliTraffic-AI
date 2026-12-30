import { useQuery } from "@tanstack/react-query";
import { Suspense } from "react";
import { NavLink, Outlet } from "react-router";
import { api } from "../lib/api";
import { useAuth, useUser } from "../lib/auth";
import type { AppNotification, Page, Role } from "../lib/types";
import { Loading } from "./ui";

const links: Record<Role, [string, string][]> = {
  OFFICER: [
    ["/", "Overview"],
    ["/review", "Review violations"],
    ["/videos", "Videos"],
    ["/fines", "Fines"],
    ["/appeals", "Appeals"],
    ["/vehicles", "Vehicles"],
  ],
  ADMIN: [
    ["/", "Overview"],
    ["/videos", "Videos"],
    ["/fines", "Fines"],
    ["/vehicles", "Vehicles"],
    ["/cameras", "Cameras"],
    ["/rules", "Fine rules"],
    ["/users", "Users"],
    ["/audit", "Audit log"],
  ],
  OWNER: [
    ["/", "My fines"],
    ["/vehicles", "My vehicles"],
    ["/notifications", "Messages"],
  ],
};

export function Logo() {
  return (
    <span className="flex items-center gap-2.5 text-xl font-semibold">
      <img src="/favicon.svg" alt="" className="size-8" />
      IntelliTraffic
    </span>
  );
}

export function Shell() {
  const user = useUser();
  const { signOut } = useAuth();
  const inbox = useQuery({
    queryKey: ["notifications", 0],
    queryFn: () => api.get<Page<AppNotification>>("/notifications?limit=20"),
    enabled: user.role === "OWNER",
  });
  const unread = inbox.data?.items.filter((n) => !n.read_at).length ?? 0;

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[15rem_1fr]">
      <a
        href="#content"
        className="sr-only focus:not-sr-only focus:absolute focus:z-10 focus:bg-white focus:p-3"
      >
        Skip to content
      </a>
      <header className="on-sign bg-sign px-4 py-3 text-white lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col lg:px-3 lg:py-5">
        <div className="lg:mb-6 lg:px-3">
          <Logo />
        </div>
        <nav
          aria-label="Main"
          className="-mx-1 mt-3 flex gap-1 overflow-x-auto p-1 lg:mt-0 lg:flex-col"
        >
          {links[user.role].map(([to, label]) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              className="flex min-h-11 items-center justify-between gap-2 rounded-md px-3 font-medium whitespace-nowrap hover:bg-sign-deep aria-[current=page]:bg-white aria-[current=page]:text-sign"
            >
              {label}
              {to === "/notifications" && unread > 0 && (
                <span className="rounded-full bg-plate px-2 text-sm font-semibold text-ink">
                  {unread}
                  <span className="sr-only"> unread</span>
                </span>
              )}
            </NavLink>
          ))}
        </nav>
        <div className="mt-2 flex items-center justify-between gap-3 border-t border-white/25 pt-2 lg:mt-auto lg:block lg:px-3 lg:pt-4">
          <p className="truncate">{user.full_name}</p>
          <button type="button" onClick={signOut} className="min-h-11 underline underline-offset-4">
            Sign out
          </button>
        </div>
      </header>
      <main id="content" className="min-w-0 px-4 py-6 lg:px-10 lg:py-9">
        <Suspense fallback={<Loading />}>
          <Outlet />
        </Suspense>
      </main>
    </div>
  );
}
