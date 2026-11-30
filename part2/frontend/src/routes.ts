import { useCallback, useEffect, useState } from "react";

export const pages = [
  { id: "today", label: "Today" },
  { id: "visibility", label: "Visibility" },
  { id: "moves", label: "Shelf moves" },
  { id: "stock", label: "Stock" },
  { id: "trust", label: "Data trust" },
] as const;

export type PageId = (typeof pages)[number]["id"];

export function pageFromHash(hash: string): PageId {
  const id = hash.replace(/^#\/?/, "");
  const match = pages.find((page) => page.id === id);
  return match ? match.id : "today";
}

/** Hash routing keeps every page bookmarkable and the browser back button working without a router dependency. */
export function useHashPage(): [PageId, (page: PageId) => void] {
  const [page, setPage] = useState<PageId>(() => pageFromHash(window.location.hash));
  useEffect(() => {
    const sync = () => setPage(pageFromHash(window.location.hash));
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);
  const navigate = useCallback((next: PageId) => {
    if (window.location.hash !== `#/${next}`) window.location.hash = `/${next}`;
    setPage(next);
  }, []);
  return [page, navigate];
}
