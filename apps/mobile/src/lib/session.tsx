import React, { createContext, useContext, useEffect, useState } from "react";
import { DEMO_USERS, DemoUser } from "./demo-users";

export interface SessionContextType {
  user: DemoUser;
  setUser: (user: DemoUser) => void;
  users: DemoUser[];
}

const STORAGE_KEY = "dg_demo_user";

const SessionContext = createContext<SessionContextType | null>(null);

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [user, setUserState] = useState<DemoUser>(DEMO_USERS[0]);

  useEffect(() => {
    if (typeof window !== "undefined" && window.localStorage) {
      try {
        const savedId = window.localStorage.getItem(STORAGE_KEY);
        if (savedId) {
          const found = DEMO_USERS.find((u) => u.id === savedId);
          if (found) {
            setUserState(found);
          }
        }
      } catch {
        // Ignore localStorage access errors
      }
    }
  }, []);

  const setUser = (newUser: DemoUser) => {
    setUserState(newUser);
    if (typeof window !== "undefined" && window.localStorage) {
      try {
        window.localStorage.setItem(STORAGE_KEY, newUser.id);
      } catch {
        // Ignore localStorage access errors
      }
    }
  };

  return (
    <SessionContext.Provider value={{ user, setUser, users: DEMO_USERS }}>
      {children}
    </SessionContext.Provider>
  );
}

export function useSession(): SessionContextType {
  const context = useContext(SessionContext);
  if (!context) {
    throw new Error("useSession must be used within a SessionProvider");
  }
  return context;
}
