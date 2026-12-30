import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { Button, Empty, ErrorNote, Loading, Pager, PageTitle } from "../components/ui";
import { api } from "../lib/api";
import { formatDateTime } from "../lib/format";
import type { AppNotification, Page } from "../lib/types";

const SIZE = 20;

export default function Notifications() {
  const cache = useQueryClient();
  const [offset, setOffset] = useState(0);
  const inbox = useQuery({
    queryKey: ["notifications", offset],
    queryFn: () =>
      api.get<Page<AppNotification>>(`/notifications?limit=${SIZE}&offset=${offset}`),
  });
  const read = useMutation({
    mutationFn: () => api.post("/notifications/read"),
    onSuccess: () => cache.invalidateQueries({ queryKey: ["notifications"] }),
  });
  const items = inbox.data?.items ?? [];
  return (
    <>
      <PageTitle
        actions={
          items.some((n) => !n.read_at) && (
            <Button kind="plain" busy={read.isPending} onClick={() => read.mutate()}>
              Mark all as read
            </Button>
          )
        }
      >
        Messages
      </PageTitle>
      <ErrorNote error={inbox.error ?? read.error} />
      {inbox.isPending && <Loading />}
      {inbox.data?.total === 0 && (
        <Empty title="No messages">Notices about fines, payments and appeals arrive here.</Empty>
      )}
      <ul className="max-w-3xl space-y-3">
        {items.map((item) => (
          <li
            key={item.id}
            className={`rounded-md border border-line bg-white p-4 ${item.read_at ? "" : "border-l-4 border-l-plate"}`}
          >
            <p className="flex flex-wrap justify-between gap-2">
              <span className="font-semibold">
                {item.title}
                {!item.read_at && <span className="sr-only"> (unread)</span>}
              </span>
              <span className="text-sm text-muted">{formatDateTime(item.created_at)}</span>
            </p>
            <p className="mt-2 whitespace-pre-line">{item.body}</p>
            {item.fine_id && (
              <Link
                to={`/fines/${item.fine_id}`}
                className="mt-1 inline-flex min-h-11 items-center font-semibold text-sign underline"
              >
                Open fine
              </Link>
            )}
          </li>
        ))}
      </ul>
      <Pager total={inbox.data?.total ?? 0} offset={offset} size={SIZE} onChange={setOffset} />
    </>
  );
}
