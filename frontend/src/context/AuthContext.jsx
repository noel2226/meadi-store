import { createContext, useContext, useEffect, useRef, useState } from "react";
import {
  login as loginRequest,
  logout as logoutRequest,
  sessionStatus,
} from "../services/authService";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [authenticated, setAuthenticated] = useState(false);
  const [checking, setChecking] = useState(true);
  const mounted = useRef(false);
  const sessionChangeStarted = useRef(false);

  useEffect(() => {
    mounted.current = true;
    let cancelled = false;

    async function restoreSession() {
      let signedIn = false;
      try {
        signedIn = await sessionStatus();
      } catch {
        // Keep the dashboard signed out if the server cannot confirm the session.
      }
      if (!cancelled && !sessionChangeStarted.current) {
        setAuthenticated(signedIn);
        setChecking(false);
      }
    }

    void restoreSession();
    return () => {
      cancelled = true;
      mounted.current = false;
    };
  }, []);

  async function changeSession(request, signedIn) {
    sessionChangeStarted.current = true;
    try {
      await request;
      if (mounted.current) setAuthenticated(signedIn);
    } finally {
      if (mounted.current) setChecking(false);
    }
  }

  function login(email, password) {
    return changeSession(loginRequest(email, password), true);
  }

  function logout() {
    return changeSession(logoutRequest(), false);
  }

  return (
    <AuthContext.Provider value={{ authenticated, checking, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (context === null) {
    throw new Error("useAuth must be used within an AuthProvider.");
  }
  return context;
}
