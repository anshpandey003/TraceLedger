"use client";

import { useEffect, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useAuth } from "./AuthProvider";

const publicRoutes = ["/login", "/register"];

export default function AuthBoundary({
  children,
}: {
  children: ReactNode;
}) {
  const { user, loading } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const isPublicRoute = publicRoutes.includes(pathname);

  useEffect(() => {
    if (loading) return;

    if (!user && !isPublicRoute) {
      const requestedPath = pathname + window.location.search;
      router.replace(`/login?next=${encodeURIComponent(requestedPath)}`);
    } else if (user && isPublicRoute) {
      const params = new URLSearchParams(window.location.search);
      const requestedPath = params.get("next");
      const safePath =
        requestedPath &&
        requestedPath.startsWith("/") &&
        !requestedPath.startsWith("//")
          ? requestedPath
          : "/";

      router.replace(safePath);
    }
  }, [user, loading, isPublicRoute, pathname, router]);

  if (loading || (!user && !isPublicRoute) || (user && isPublicRoute)) {
    return (
      <main className="auth-loading">
        <img
          className="auth-loading-logo"
          src="/brand/traceledger-logo-dark.svg"
          alt="TraceLedger"
          width="240"
          height="59"
/>
        <p>Preparing your workspace...</p>
      </main>
    );
  }

  return children;
}
