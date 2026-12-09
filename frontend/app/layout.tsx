
import type { Metadata } from "next";
import "./globals.css";
import { ThemeProvider } from "@/components/theme/ThemeProvider";
import { AuthProvider } from "@/components/auth/AuthProvider";
import AuthBoundary from "@/components/auth/AuthBoundary";

export const metadata: Metadata = {
  title: "TraceLedger",
  description:
    "Evidence verification and investigation for technical and business claims.",
  icons: {
    icon: [
      {
        url: "/brand/favicon-light.svg",
        media: "(prefers-color-scheme: light)",
        type: "image/svg+xml",
      },
      {
        url: "/brand/traceledger-symbol-dark.svg",
        media: "(prefers-color-scheme: dark)",
        type: "image/svg+xml",
      },
    ],
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body>
        <ThemeProvider><AuthProvider><AuthBoundary>{children}</AuthBoundary></AuthProvider></ThemeProvider>
      </body>
    </html>
  );
}
