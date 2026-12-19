import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ServiceSwitcher } from "@/features/ServiceSwitcher";
import { useSessionStore } from "@/stores/session";

vi.mock("@/api/client", () => ({ api: vi.fn() }));
import { api } from "@/api/client";

function renderWith(services: unknown[]) {
  (api as unknown as ReturnType<typeof vi.fn>).mockResolvedValue(services);
  useSessionStore.getState().setSession({ access_token: "x", expires_in: 1, user: {} as never, tenant: { id: "t1" } as never,
    tenants: [], permissions: [], platform_capabilities: [] });
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><ServiceSwitcher /></QueryClientProvider>);
}

describe("ServiceSwitcher", () => {
  it("stays hidden for users assigned to no service", async () => {
    renderWith([]);
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByTestId("service-switcher")).toBeNull();
  });

  it("shows the shared space by default when services exist", async () => {
    renderWith([{ id: "s1", code: "RH", name: "Ressources humaines", description: null }]);
    expect(await screen.findByTestId("service-switcher")).toHaveTextContent("Tous les services");
  });
});
