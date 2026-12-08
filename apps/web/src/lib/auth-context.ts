import { createContext } from "react";
import type { User, WorkspaceBrief } from "../types/api";

export interface AuthState {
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

export const AuthContext = createContext<AuthState | null>(null);
