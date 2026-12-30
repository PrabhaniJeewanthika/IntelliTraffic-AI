import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../lib/api";
import type { EvidenceItem } from "../lib/types";
import { Empty, ErrorNote } from "./ui";

const names: Record<EvidenceItem["kind"], string> = {
  ANNOTATED: "Marked picture",
  CLIP: "Video clip",
  VEHICLE: "Vehicle",
  PLATE: "Number plate",
  FRAME: "Full picture",
};
const order = Object.keys(names) as EvidenceItem["kind"][];

export function EvidenceViewer({ items }: { items: EvidenceItem[] }) {
  const sorted = [...items].sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind));
  const [chosen, setChosen] = useState<number | null>(null);
  const current = sorted.find((e) => e.id === chosen) ?? sorted[0];
  if (!current) return <Empty title="No evidence was stored" />;
  return (
    <section aria-label="Evidence">
      <EvidenceFile key={current.id} item={current} />
      <div className="mt-3 flex flex-wrap gap-2">
        {sorted.map((item) => (
          <button
            key={item.id}
            type="button"
            aria-pressed={item.id === current.id}
            onClick={() => setChosen(item.id)}
            className="min-h-11 rounded-md border border-line bg-white px-3 font-medium hover:border-muted aria-pressed:border-sign aria-pressed:bg-sign aria-pressed:text-white"
          >
            {names[item.kind]}
          </button>
        ))}
      </div>
    </section>
  );
}

/** Evidence needs the access token, so it is fetched instead of linked. */
function EvidenceFile({ item }: { item: EvidenceItem }) {
  const file = useQuery({
    queryKey: ["evidence", item.id],
    queryFn: () => api.blob(`/evidence/${item.id}/file`),
    staleTime: Number.POSITIVE_INFINITY,
    gcTime: 60_000,
    enabled: !item.purged_at,
  });
  const [url, setUrl] = useState<string>();
  useEffect(() => {
    if (!file.data) return;
    const created = URL.createObjectURL(file.data);
    setUrl(created);
    return () => URL.revokeObjectURL(created);
  }, [file.data]);

  if (item.purged_at) {
    return <Empty title="This file was deleted under the retention policy" />;
  }
  if (file.error) return <ErrorNote error={file.error} retry={() => file.refetch()} />;
  const label = `${names[item.kind]}, ${item.frame_seconds.toFixed(1)} seconds into the video`;
  return (
    <div className="grid aspect-video place-items-center overflow-hidden rounded-md bg-ink">
      {url &&
        (item.kind === "CLIP" ? (
          <video src={url} controls autoPlay muted loop aria-label={label} className="size-full" />
        ) : (
          <img src={url} alt={label} className="size-full object-contain" />
        ))}
    </div>
  );
}
