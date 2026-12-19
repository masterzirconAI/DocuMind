import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";
import { MiniMarkdown } from "@/components/MiniMarkdown";

describe("MiniMarkdown", () => {
  it("renders bold, lists and never raw HTML", () => {
    const { container } = render(<MiniMarkdown text={"**Plan**\n1. Corriger\n2. Livrer\n- point <img src=x onerror=alert(1)>"} />);
    expect(container.querySelector("strong")?.textContent).toBe("Plan");
    expect(container.querySelectorAll("ol li")).toHaveLength(2);
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toContain("<img src=x onerror=alert(1)>");
  });
});
