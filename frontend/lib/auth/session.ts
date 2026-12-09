const TOKEN_KEY = "traceledger_access_token";

export function getAccessToken(): string | null {
  if (typeof window === "undefined") return null;

  const sharedToken = window.localStorage.getItem(TOKEN_KEY);
  if (sharedToken) return sharedToken;

  // Migrate tokens created by the previous sessionStorage implementation.
  const legacyToken = window.sessionStorage.getItem(TOKEN_KEY);

  if (legacyToken) {
    window.localStorage.setItem(TOKEN_KEY, legacyToken);
    window.sessionStorage.removeItem(TOKEN_KEY);
    return legacyToken;
  }

  return null;
}

export function setAccessToken(token: string): void {
  window.localStorage.setItem(TOKEN_KEY, token);
  window.sessionStorage.removeItem(TOKEN_KEY);
}

export function clearAccessToken(): void {
  if (typeof window !== "undefined") {
    window.localStorage.removeItem(TOKEN_KEY);
    window.sessionStorage.removeItem(TOKEN_KEY);
  }
}
