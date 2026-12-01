import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
} from "react";
import { api, registerAuthHandlers } from "./api";
import { AuthConfigOut, LoginOut, UserOut } from "./types";

export interface SessionUser {
  id: string;
  name: string;
  roleLabel: string;
  emailVerified: boolean;
  isAdmin: boolean;
}

export interface SessionContextType {
  user: SessionUser | null;
  token: string | null;
  ready: boolean;
  config: AuthConfigOut | null;
  login: (email: string, password: string) => Promise<void>;
  signup: (email: string, displayName: string, password: string) => Promise<void>;
  demoLogin: (userId: string, name: string, roleLabel: string) => Promise<void>;
  logout: () => Promise<void>;
  actAs: (user: Pick<SessionUser, "id" | "name" | "roleLabel">) => Promise<void>;
  refreshUser: () => Promise<void>;
}

const SessionContext = createContext<SessionContextType | null>(null);

function resolveRoleLabel(
  authUser: UserOut,
  authConfig: AuthConfigOut | null
): string {
  if (authUser.is_admin) {
    return "Admin";
  }
  const demoMatch = authConfig?.demo_users?.find((d) => d.id === authUser.id);
  if (demoMatch) {
    return demoMatch.role_label;
  }
  return "Freelancer";
}

function toSessionUser(
  authUser: UserOut,
  authConfig: AuthConfigOut | null,
  overrideName?: string,
  overrideRoleLabel?: string
): SessionUser {
  return {
    id: authUser.id,
    name: overrideName || authUser.display_name,
    roleLabel: authUser.is_admin
      ? "Admin"
      : overrideRoleLabel || resolveRoleLabel(authUser, authConfig),
    emailVerified: authUser.email_verified,
    isAdmin: authUser.is_admin,
  };
}

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<SessionUser | null>(null);
  // Access token is kept in memory only (never in localStorage) on every
  // platform. On web, the httpOnly cookie is an extra that restores the
  // session after a page reload when the API is on the same site.
  const [token, setTokenState] = useState<string | null>(null);
  const tokenRef = useRef<string | null>(null);
  const [ready, setReady] = useState<boolean>(false);
  const [config, setConfig] = useState<AuthConfigOut | null>(null);
  const configRef = useRef<AuthConfigOut | null>(null);

  const setInMemoryToken = useCallback((nextToken: string | null) => {
    tokenRef.current = nextToken;
    setTokenState(nextToken);
  }, []);

  const clearSession = useCallback(() => {
    setInMemoryToken(null);
    setUser(null);
  }, [setInMemoryToken]);

  useEffect(() => {
    return registerAuthHandlers({
      getToken: () => tokenRef.current,
      onUnauthorized: clearSession,
    });
  }, [clearSession]);

  useEffect(() => {
    let cancelled = false;

    const bootstrap = async () => {
      let loadedConfig: AuthConfigOut | null = null;
      try {
        loadedConfig = await api<AuthConfigOut>("/auth/config");
        if (!cancelled) {
          configRef.current = loadedConfig;
          setConfig(loadedConfig);
        }
      } catch {
        // If config fails to load, still proceed so login screen can render
      }

      // On web the httpOnly cookie may already be present; on native there is
      // no token in memory after a restart, so GET /auth/me returns 401 and
      // the user logs in again (fine for a prototype).
      try {
        const me = await api<UserOut>("/auth/me");
        if (!cancelled) {
          setUser(toSessionUser(me, loadedConfig));
        }
      } catch {
        if (!cancelled) {
          setUser(null);
        }
      } finally {
        if (!cancelled) {
          setReady(true);
        }
      }
    };

    void bootstrap();

    return () => {
      cancelled = true;
    };
  }, []);

  const applyLoginResponse = useCallback(
    (
      res: LoginOut,
      overrideName?: string,
      overrideRoleLabel?: string
    ) => {
      setInMemoryToken(res.access_token);
      setUser(
        toSessionUser(
          res.user,
          configRef.current,
          overrideName,
          overrideRoleLabel
        )
      );
    },
    [setInMemoryToken]
  );

  const refreshUser = useCallback(async () => {
    const me = await api<UserOut>("/auth/me");
    setUser(toSessionUser(me, configRef.current));
  }, []);

  const login = useCallback(
    async (email: string, password: string) => {
      const res = await api<LoginOut>("/auth/login", {
        method: "POST",
        json: { email, password },
      });
      applyLoginResponse(res);
    },
    [applyLoginResponse]
  );

  const signup = useCallback(
    async (email: string, displayName: string, password: string) => {
      await api<UserOut>("/auth/signup", {
        method: "POST",
        json: {
          email,
          display_name: displayName,
          password,
        },
      });
      await login(email, password);
    },
    [login]
  );

  const demoLogin = useCallback(
    async (userId: string, name: string, roleLabel: string) => {
      const res = await api<LoginOut>("/auth/demo-login", {
        method: "POST",
        json: { user_id: userId },
      });
      applyLoginResponse(res, name, roleLabel);
    },
    [applyLoginResponse]
  );

  const logout = useCallback(async () => {
    try {
      await api<void>("/auth/logout", { method: "POST" });
    } catch {
      // Clear local session even if the server cookie is already gone
    } finally {
      clearSession();
    }
  }, [clearSession]);

  const actAs = useCallback(
    async (targetUser: Pick<SessionUser, "id" | "name" | "roleLabel">) => {
      await demoLogin(targetUser.id, targetUser.name, targetUser.roleLabel);
    },
    [demoLogin]
  );

  return (
    <SessionContext.Provider
      value={{
        user,
        token,
        ready,
        config,
        login,
        signup,
        demoLogin,
        logout,
        actAs,
        refreshUser,
      }}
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
