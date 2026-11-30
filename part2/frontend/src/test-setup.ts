import "@testing-library/jest-dom/vitest";

// jsdom has no layout engine; page changes call scrollTo, which jsdom only logs as unimplemented.
window.scrollTo = () => {};
