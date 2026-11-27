"use client";

import { useEffect, useState } from "react";
import { useTheme } from "@/components/theme/ThemeProvider";

function getGreeting() {
  const hour = new Date().getHours();

  if (hour >= 5 && hour < 12) return "Good morning.";
  if (hour >= 12 && hour < 17) return "Good afternoon.";
  if (hour >= 17 && hour < 21) return "Good evening.";

  return "Good night.";
}

export default function Topbar() {
  const { theme, toggleTheme } = useTheme();
  const [greeting, setGreeting] = useState("Hello.");

  useEffect(() => {
    const updateGreeting = () => setGreeting(getGreeting());

    updateGreeting();

    const interval = setInterval(updateGreeting, 60_000);

    return () => clearInterval(interval);
  }, []);

  return (
    <header className="topbar">
      <div>
        <div className="eyebrow">Investigation workspace</div>

        <h1>{greeting}</h1>

        <p className="page-description">
          Review what TraceLedger has investigated and what still needs
          your attention.
        </p>
      </div>

      <div className="topbar-actions">
        <button
          type="button"
          className="secondary-button theme-toggle"
          onClick={toggleTheme}
          aria-label={`Switch to ${theme === "light" ? "dark" : "light"} mode`}
          title={`Switch to ${theme === "light" ? "dark" : "light"} mode`}
        >
          <span aria-hidden="true">
            {theme === "light" ? "\u263E" : "\u2600"}
          </span>
          <span>{theme === "light" ? "Dark mode" : "Light mode"}</span>
        </button>
      </div>
    </header>
  );
}