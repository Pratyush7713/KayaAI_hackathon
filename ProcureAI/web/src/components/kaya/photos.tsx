"use client";

import * as React from "react";
import { ImagePlus, Loader2, Paperclip, X } from "lucide-react";
import { kaya, fileUrl, type Attachment } from "@/lib/kaya";
import { useLive } from "@/lib/live";
import { cn } from "@/lib/utils";

/** Thumbnails of photos on a message; click opens the full photo. */
export function PhotoStrip({ items, className }: { items?: Attachment[] | null; className?: string }) {
  if (!items?.length) return null;
  return (
    <div className={cn("mt-1.5 flex flex-wrap gap-1.5", className)}>
      {items.map((a) => (
        <a key={a.id} href={fileUrl(a)} target="_blank" rel="noreferrer" title={a.name}
          className="block h-20 w-20 overflow-hidden rounded-lg border border-black/10 bg-canvas">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={fileUrl(a)} alt={a.name} className="h-full w-full object-cover" loading="lazy" />
        </a>
      ))}
    </div>
  );
}

/** Photos picked for the next message: uploaded straight away (stored on this machine), sent by id. */
export function usePhotos() {
  const { actor } = useLive();
  const [items, setItems] = React.useState<Attachment[]>([]);
  const [uploading, setUploading] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const add = React.useCallback(async (files: FileList | File[] | null) => {
    const list = Array.from(files ?? []).filter((f) => f.type.startsWith("image/"));
    if (!actor || !list.length) return;
    setUploading(true);
    setError(null);
    try {
      const up = await kaya.upload(actor.email, list);
      setItems((cur) => [...cur, ...up].slice(0, 10));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setUploading(false);
    }
  }, [actor]);
  return {
    items, uploading, error, add,
    remove: (id: string) => setItems((cur) => cur.filter((a) => a.id !== id)),
    clear: () => { setItems([]); setError(null); },
    ids: items.map((a) => a.id),
    /** paste a screenshot / photo straight into the text box */
    onPaste: (e: React.ClipboardEvent) => {
      const files = Array.from(e.clipboardData.files);
      if (files.some((f) => f.type.startsWith("image/"))) {
        e.preventDefault();
        add(files);
      }
    },
  };
}

export function AttachButton({ onFiles, disabled, busy, label = "Attach photos" }: { onFiles: (f: FileList | null) => void; disabled?: boolean; busy?: boolean; label?: string }) {
  const ref = React.useRef<HTMLInputElement>(null);
  return (
    <>
      <input ref={ref} type="file" accept="image/jpeg,image/png,image/webp,image/gif" multiple hidden
        onChange={(e) => { onFiles(e.target.files); e.target.value = ""; }} aria-label={label} />
      <button type="button" onClick={() => ref.current?.click()} disabled={disabled || busy} title={`${label} (JPEG, PNG, WebP; up to 10, 8 MB each)`}
        className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl text-ink-500 hover:bg-canvas hover:text-ink-900 disabled:opacity-40" aria-label={label}>
        {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Paperclip className="h-4 w-4" />}
      </button>
    </>
  );
}

/** The picked photos above the text box, each removable. */
export function PendingPhotos({ items, onRemove, error }: { items: Attachment[]; onRemove: (id: string) => void; error?: string | null }) {
  if (!items.length && !error) return null;
  return (
    <div className="flex flex-wrap items-center gap-2 px-1 pb-1.5">
      {items.map((a) => (
        <div key={a.id} className="relative h-14 w-14 overflow-hidden rounded-lg border border-line">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={fileUrl(a)} alt={a.name} className="h-full w-full object-cover" />
          <button type="button" onClick={() => onRemove(a.id)} aria-label={`Remove ${a.name}`}
            className="absolute right-0.5 top-0.5 rounded-full bg-black/60 p-0.5 text-white hover:bg-black/80">
            <X className="h-3 w-3" />
          </button>
        </div>
      ))}
      {items.length > 0 && <span className="flex items-center gap-1 text-[11.5px] text-ink-500"><ImagePlus className="h-3.5 w-3.5" /> {items.length} photo{items.length > 1 ? "s" : ""} will go with this message</span>}
      {error && <span className="text-[12px] text-red-600">{error}</span>}
    </div>
  );
}
