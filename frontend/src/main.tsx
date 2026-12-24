import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AuthProvider } from "@/lib/auth";
import { ThemeProvider } from "@/lib/ThemeProvider";
import { ToastProvider } from "@/components/kit";
import App from "./App";
import "./index.css";
import { bootstrapPersistedTheme } from "@/lib/theme";
import { tokens } from "@/lib/api";

if (tokens.access) bootstrapPersistedTheme();

const client = new QueryClient({ defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false, staleTime: 30_000 } } });

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <QueryClientProvider client={client}>
      <BrowserRouter>
        <AuthProvider><ThemeProvider><ToastProvider><App /></ToastProvider></ThemeProvider></AuthProvider>
      </BrowserRouter>
    </QueryClientProvider>
  </React.StrictMode>,
);
