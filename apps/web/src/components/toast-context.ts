import { createContext, useContext } from "react";

export type ToastTone = "info" | "success" | "warning" | "error";

export interface ToastInput {
  title: string;
  description?: string;
  tone?: ToastTone;
  durationMs?: number;
}

export interface ToastContextValue {
  push: (toast: ToastInput) => void;
  success: (title: string, description?: string) => void;
  error: (title: string, description?: string) => void;
  info: (title: string, description?: string) => void;
}

const noop = () => {};

export const ToastContext = createContext<ToastContextValue>({
  push: noop,
  success: noop,
  error: noop,
  info: noop,
});

export function useToast(): ToastContextValue {
  return useContext(ToastContext);
}
