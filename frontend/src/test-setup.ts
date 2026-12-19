import "@testing-library/jest-dom/vitest";

// The UI is written in French; pin it so assertions do not depend on the machine locale.
localStorage.setItem("documind-lang", "fr");
