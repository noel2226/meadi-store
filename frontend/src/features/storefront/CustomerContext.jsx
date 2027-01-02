import { createContext, useContext, useEffect, useRef, useState } from "react";
import { getCustomerProfile, loginRequest, logoutRequest } from "../../services/customerAccountService.js";

export const CustomerContext = createContext(null);

export function CustomerProvider({ children }) {
  const [customer, setCustomer] = useState(null);
  const [checking, setChecking] = useState(true);
  const [sessionError, setSessionError] = useState(false);
  const [revision, setRevision] = useState(0);
  const generation = useRef(0);
  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    const current = ++generation.current;
    setSessionError(false);
    getCustomerProfile().then((profile) => {
      if (mounted.current && generation.current === current) setCustomer(profile);
    }).catch((error) => {
      if (mounted.current && generation.current === current && ![401, 403].includes(error.status)) setSessionError(true);
    }).finally(() => {
      if (mounted.current && generation.current === current) setChecking(false);
    });
    return () => { mounted.current = false; generation.current++; };
  }, [revision]);
  async function login(email, password) {
    const current = ++generation.current;
    try {
      await loginRequest(email, password);
      const profile = await getCustomerProfile();
      if (mounted.current && generation.current === current) {
        setCustomer(profile);
        setSessionError(false);
      }
      return profile;
    } finally { if (mounted.current && generation.current === current) setChecking(false); }
  }
  async function logout() {
    const current = ++generation.current;
    try {
      await logoutRequest();
      if (mounted.current && generation.current === current) {
        setCustomer(null);
        setSessionError(false);
      }
    } finally { if (mounted.current && generation.current === current) setChecking(false); }
  }
  function refresh(profile) { if (mounted.current) { setCustomer(profile); setSessionError(false); } }
  function clear() { if (mounted.current) setCustomer(null); }
  return <CustomerContext.Provider value={{ customer, checking, sessionError,
    retrySession: () => { setChecking(true); setRevision((value) => value + 1); },
    login, logout, refresh, clear }}>{children}</CustomerContext.Provider>;
}

export function useCustomer() {
  const context = useContext(CustomerContext);
  if (!context) throw new Error("CustomerProvider is required");
  return context;
}
