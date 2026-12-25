import React from "react";
import ReactDOM from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "react-router-dom";
import { Toaster } from "sonner";
import { ConfirmHost } from "@/components/ui/confirm";
import "@fontsource-variable/inter";
import "@/styles/globals.css";
import { router } from "@/routes";
import { ApiError } from "@/api/client";
import { applyTheme, useUiStore } from "@/stores/session";
import { installErrorCapture } from "@/stores/errors";

applyTheme(useUiStore.getState().theme);
installErrorCapture();

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      retry: (count, err) => !(err instanceof ApiError && [401, 403, 404].includes(err.status)) && count < 2,
      refetchOnWindowFocus: false,
    },
  },
});

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
      <Toaster richColors position="top-right" offset={72} closeButton />
      <ConfirmHost />
    </QueryClientProvider>
  </React.StrictMode>,
);
