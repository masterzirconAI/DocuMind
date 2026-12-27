import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApprovalWait } from "@/features/auth/ApprovalWait";

const pending = { status: "pending" as const, number: 42, expires_in: 120 };
const reply = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });

describe("ApprovalWait", () => {
  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

  it("shows the number, then opens the session once the phone approves", async () => {
    const session = { access_token: "x" };
    const fetch = vi.fn()
      .mockResolvedValueOnce(reply(200, pending))
      .mockResolvedValueOnce(reply(200, { ...pending, status: "approved" }))
      .mockResolvedValueOnce(reply(200, session));
    vi.stubGlobal("fetch", fetch);
    const onSession = vi.fn();
    render(<ApprovalWait initial={pending} onSession={onSession} onBack={() => undefined} />);
    expect(screen.getByTestId("approval-number").textContent).toBe("42");
    await act(() => vi.advanceTimersByTimeAsync(2000));
    expect(onSession).not.toHaveBeenCalled();
    await act(() => vi.advanceTimersByTimeAsync(6000));
    expect(onSession).toHaveBeenCalledExactlyOnceWith(session);
    expect(fetch).toHaveBeenCalledTimes(3);
  });

  it("explains a refusal and stops asking", async () => {
    const fetch = vi.fn().mockResolvedValue(reply(200, { ...pending, status: "denied" }));
    vi.stubGlobal("fetch", fetch);
    render(<ApprovalWait initial={pending} onSession={vi.fn()} onBack={() => undefined} />);
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(screen.getByRole("alert").textContent).toContain("Connexion refusée");
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});
