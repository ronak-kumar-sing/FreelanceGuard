import React, { createContext, useContext, useEffect, useState } from "react";
import { DEMO_USERS, DemoUser } from "./demo-users";

export interface SessionContextType {
  user: DemoUser;
  setUser: (user: DemoUser) => void;
  actAs: (user: DemoUser) => void;
  users: DemoUser[];
  clearCustomUser?: () => void;
}

const STORAGE_KEY = "fg_demo_user";

const SessionContext = createContext<SessionContextType | null>(null);

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [user, setUserState] = useState<DemoUser>(DEMO_USERS[0]);
  const [customUser, setCustomUser] = useState<DemoUser | null>(null);

  useEffect(() => {
    if (typeof window !== "undefined" && window.localStorage) {
      try {
        const saved = window.localStorage.getItem(STORAGE_KEY);
        if (saved) {
          try {
            const parsed: unknown = JSON.parse(saved);
            if (
              parsed &&
              typeof parsed === "object" &&
              "id" in parsed &&
              typeof (parsed as { id: unknown }).id === "string"
            ) {
              const obj = parsed as {
                id: string;
                name?: unknown;
                roleLabel?: unknown;
              };
              const found = DEMO_USERS.find((u) => u.id === obj.id);
              if (found) {
                setUserState(found);
              } else {
                const restored: DemoUser = {
                  id: obj.id,
                  name: typeof obj.name === "string" ? obj.name : "Candidate",
                  roleLabel:
                    typeof obj.roleLabel === "string"
                      ? obj.roleLabel
                      : "Invited freelancer",
                };
                setCustomUser(restored);
                setUserState(restored);
              }
            } else if (typeof parsed === "string") {
              const found = DEMO_USERS.find((u) => u.id === parsed);
              if (found) {
                setUserState(found);
              }
            }
          } catch {
            const found = DEMO_USERS.find((u) => u.id === saved);
            if (found) {
              setUserState(found);
            }
          }
        }
      } catch {
        // Ignore localStorage access errors
      }
    }
  }, []);

  const setUser = (newUser: DemoUser) => {
    setUserState(newUser);
    const isSeeded = DEMO_USERS.some((u) => u.id === newUser.id);
    if (!isSeeded) {
      setCustomUser(newUser);
    }
    if (typeof window !== "undefined" && window.localStorage) {
      try {
        window.localStorage.setItem(STORAGE_KEY, JSON.stringify(newUser));
      } catch {
        // Ignore localStorage access errors
      }
    }
  };

  const actAs = (newUser: DemoUser) => {
    setUser(newUser);
  };

  const clearCustomUser = () => {
    setCustomUser(null);
    setUser(DEMO_USERS[0]);
  };

  const users = customUser ? [...DEMO_USERS, customUser] : DEMO_USERS;

  return (
    <SessionContext.Provider
      value={{ user, setUser, actAs, users, clearCustomUser }}
    >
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
