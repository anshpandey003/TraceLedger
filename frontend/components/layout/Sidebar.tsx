
"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import type { ReactNode } from "react";
import { useTheme } from "@/components/theme/ThemeProvider";
import { useAuth } from "@/components/auth/AuthProvider";

function BrandMark() {
  const { theme } = useTheme();

  const logo =
    theme === "dark"
      ? "/brand/traceledger-symbol-dark.svg"
      : "/brand/traceledger-symbol-light.svg";

  return (
    <div className="sidebar-logo" aria-label="TraceLedger">
      <img src={logo} alt="" aria-hidden="true" />
    </div>
  );
}

function Icon({ children }: { children: ReactNode }) {
  return <span aria-hidden="true">{children}</span>;
}

export default function Sidebar() {
  const pathname = usePathname();
  const router = useRouter();
  const { logout } = useAuth();

  function handleLogout() {
    logout();
    router.replace("/login");
  }

  const isActive = (href: string) => {
  if (href === "/") {
    return pathname === "/";
  }

  if (href === "/investigations") {
    return (
      pathname === "/investigations" ||
      (pathname.startsWith("/investigations/") &&
        pathname !== "/investigations/new")
    );
  }

    return pathname === href || pathname.startsWith(`${href}/`);
  };

  const navClass = (href: string) =>
    `sidebar-nav-item${isActive(href) ? " active" : ""}`;

  return (
    <aside className="sidebar">
      <Link href="/" className="sidebar-brand">
        <BrandMark />
        <div className="sidebar-brand-name">TraceLedger</div>
      </Link>

      <nav className="sidebar-nav" aria-label="Main navigation">
        <Link
          href="/"
          className={navClass("/")}
          aria-current={isActive("/") ? "page" : undefined}
        >
          <Icon>⌂</Icon>
          <span>Dashboard</span>
        </Link>

        <Link
          href="/investigations"
          className={navClass("/investigations")}
          aria-current={isActive("/investigations") ? "page" : undefined}
        >
          <Icon>◈</Icon>
          <span>Investigations</span>
        </Link>

        <Link
          href="/investigations/new"
          className={navClass("/investigations/new")}
          aria-current={isActive("/investigations/new") ? "page" : undefined}
        >
          <Icon>＋</Icon>
          <span>New Investigation</span>
        </Link>

        <Link
          href="/documents"
          className={navClass("/documents")}
          aria-current={isActive("/documents") ? "page" : undefined}
        >
          <Icon>▤</Icon>
          <span>Documents</span>
        </Link>

        <Link
          href="/evidence"
          className={navClass("/evidence")}
          aria-current={isActive("/evidence") ? "page" : undefined}
        >
          <Icon>◇</Icon>
          <span>Evidence</span>
        </Link>

        <Link
          href="/evaluation"
          className={navClass("/evaluation")}
          aria-current={isActive("/evaluation") ? "page" : undefined}
        >
          <Icon>⌁</Icon>
          <span>Evaluation</span>
        </Link>
      </nav>

      <nav className="sidebar-nav" aria-label="Preferences">
        <Link
          href="/settings"
          className={navClass("/settings")}
          aria-current={isActive("/settings") ? "page" : undefined}
        >
          <Icon>⚙</Icon>
          <span>Settings</span>
        </Link>
      </nav>

      <div className="sidebar-footer">
        <div>Personal Workspace</div>
        <div>Local development</div>
        <button
          type="button"
          className="sidebar-logout"
          onClick={handleLogout}
        >
          <span aria-hidden="true">↪</span>
          <span>Logout</span>
        </button>
      </div>
    </aside>
  );
}
