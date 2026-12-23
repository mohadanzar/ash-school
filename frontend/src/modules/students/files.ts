import { useEffect, useState } from "react";
import { api } from "@/lib/api";

/** Uploaded files are served at /files/... and need the bearer token, so fetch them as blobs. */
const fetchBlob = async (url: string) => (await api.get<Blob>(url, { baseURL: "", responseType: "blob" })).data;

export async function openFile(url: string) {
  const blob = await fetchBlob(url);
  const href = URL.createObjectURL(blob);
  window.open(href, "_blank", "noopener");
  setTimeout(() => URL.revokeObjectURL(href), 60_000);
}

export function useBlobUrl(url: string | null | undefined) {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    if (!url) { setSrc(null); return; }
    let href: string | null = null;
    let dead = false;
    fetchBlob(url).then((b) => { if (!dead) { href = URL.createObjectURL(b); setSrc(href); } }).catch(() => { if (!dead) setSrc(null); });
    return () => { dead = true; if (href) URL.revokeObjectURL(href); };
  }, [url]);
  return src;
}
