import { createContext, useContext, useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch, ApiRequestError, setCsrfToken } from "./api";
import type { MeResponse, Role, User, WorkspaceBrief } from "../types/api";

interface AuthState {
  user: User | null;
  workspaces: WorkspaceBrief[];
  activeWorkspace: WorkspaceBrief | null;
  setActiveWorkspaceId: (id: string) => void;
  isLoading: boolean;
  refreshAuth: () => Promise<void>;
  logout: () => Promise<void>;
  theme: "dark" | "light";
  toggleTheme: () => void;
  canWrite: boolean;
  canManage: boolean;
  isOwner: boolean;
}

const AuthContext = createContext<AuthState | null>(null);

const ROLE_WEIGHT: Record<Role, number> = {
  viewer: 1,
  developer: 2,
  admin: 3,
  owner: 4,
};

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient();
  const [activeId, setActiveId] = useState<string>(() =>
    typeof localStorage !== "undefined" ? localStorage.getItem("repozen_workspace_id") || "" : "",
  );
  const [theme, setTheme] = useState<"dark" | "light">(() => {
    if (typeof localStorage === "undefined") return "dark";
    return (localStorage.getItem("repozen_theme") as "dark" | "light") || "dark";
  });

  useEffect(() => {
    if (typeof document !== "undefined") {
      document.documentElement.classList.toggle("dark", theme === "dark");
      localStorage.setItem("repozen_theme", theme);
    }
  }, [theme]);

  const { data, isLoading, refetch } = useQuery<MeResponse | null>({
    queryKey: ["auth", "me"],
    queryFn: async () => {
      try {
        const res = await apiFetch<MeResponse>("/auth/me");
        if (res.csrf_token) setCsrfToken(res.csrf_token);
        return res;
      } catch (err) {
        if (err instanceof ApiRequestError && err.status === 401) {
          return null;
        }
        throw err;
      }
    },
    retry: false,
    staleTime: 60_000,
  });

  const workspaces = data?.workspaces || [];
  const activeWorkspace =
    workspaces.find((w) => w.id === activeId) || (workspaces.length > 0 ? workspaces[0] : null);

  useEffect(() => {
    if (activeWorkspace && activeWorkspace.id !== activeId && typeof localStorage !== "undefined") {
      setActiveId(activeWorkspace.id);
      localStorage.setItem("repozen_workspace_id", activeWorkspace.id);
    }
  }, [activeWorkspace, activeId]);

  const setActiveWorkspaceId = (id: string) => {
    setActiveId(id);
    if (typeof localStorage !== "undefined") {
      localStorage.setItem("repozen_workspace_id", id);
    }
  };

  const refreshAuth = async () => {
    await refetch();
  };

  const logout = async () => {
    try {
      await apiFetch("/auth/logout", { method: "POST" });
    } finally {
      setCsrfToken("");
      queryClient.clear();
      await refetch();
    }
  };

  const role = activeWorkspace?.role || "viewer";
  const weight = ROLE_WEIGHT[role] || 1;

  return (
    <AuthContext.Provider
      value={{
        user: data?.user || null,
        workspaces,
        activeWorkspace,
        setActiveWorkspaceId,
        isLoading,
        refreshAuth,
        logout,
        theme,
        toggleTheme: () => setTheme((prev) => (prev === "dark" ? "light" : "dark")),
        canWrite: weight >= ROLE_WEIGHT.developer,
        canManage: weight >= ROLE_WEIGHT.admin,
        isOwner: role === "owner",
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
