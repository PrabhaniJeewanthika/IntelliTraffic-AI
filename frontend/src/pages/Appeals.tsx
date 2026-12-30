import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { Button, Dialog, Empty, ErrorNote, Loading, Pager, PageTitle, Plate, Select, Status, Textarea } from "../components/ui";
import { api, query } from "../lib/api";
import { formatDateTime } from "../lib/format";
import type { Appeal, AppealStatus, Page } from "../lib/types";

const SIZE = 10;

export default function Appeals() {
  const [status, setStatus] = useState<AppealStatus | "">("OPEN");
  const [offset, setOffset] = useState(0);
  const [deciding, setDeciding] = useState<{ appeal: Appeal; accept: boolean } | null>(null);
  const appeals = useQuery({
    queryKey: ["appeals", status, offset],
    queryFn: () => api.get<Page<Appeal>>(`/appeals${query({ status, limit: SIZE, offset })}`),
  });
  return (
    <>
      <PageTitle>Appeals</PageTitle>
      <div className="mb-5 max-w-xs">
        <Select
          label="Show"
          value={status}
          onChange={(e) => {
            setStatus(e.target.value as AppealStatus | "");
            setOffset(0);
          }}
        >
          <option value="OPEN">Waiting for decision</option>
          <option value="ACCEPTED">Accepted</option>
          <option value="REJECTED">Rejected</option>
          <option value="">All</option>
        </Select>
      </div>
      <ErrorNote error={appeals.error} retry={() => appeals.refetch()} />
      {appeals.isPending && <Loading />}
      {appeals.data?.total === 0 && <Empty title="No appeals here" />}
      <ul className="max-w-4xl space-y-4">
        {appeals.data?.items.map((appeal) => (
          <li key={appeal.id} className="rounded-md border border-line bg-white p-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <span className="flex flex-wrap items-center gap-3">
                <Plate number={appeal.fine.violation.vehicle?.registration_number} />
                <Link
                  to={`/fines/${appeal.fine.id}`}
                  className="font-semibold text-sign underline"
                >
                  {appeal.fine.reference}, {appeal.fine.violation.violation_type.name}
                </Link>
              </span>
              <Status value={appeal.status} />
            </div>
            <p className="mt-3 max-w-prose whitespace-pre-line">{appeal.reason}</p>
            <p className="mt-2 text-sm text-muted">
              {appeal.fine.owner.full_name}, {formatDateTime(appeal.created_at)}
            </p>
            {appeal.decision_note && (
              <p className="mt-3 border-t border-line pt-3">Decision: {appeal.decision_note}</p>
            )}
            {appeal.status === "OPEN" && (
              <div className="mt-4 flex flex-wrap gap-3">
                <Button onClick={() => setDeciding({ appeal, accept: true })}>Accept appeal</Button>
                <Button kind="danger" onClick={() => setDeciding({ appeal, accept: false })}>
                  Reject appeal
                </Button>
              </div>
            )}
          </li>
        ))}
      </ul>
      <Pager total={appeals.data?.total ?? 0} offset={offset} size={SIZE} onChange={setOffset} />
      {deciding && <Decide {...deciding} onClose={() => setDeciding(null)} />}
    </>
  );
}

function Decide({
  appeal,
  accept,
  onClose,
}: {
  appeal: Appeal;
  accept: boolean;
  onClose: () => void;
}) {
  const cache = useQueryClient();
  const [note, setNote] = useState("");
  const [short, setShort] = useState(false);
  const save = useMutation({
    mutationFn: () => api.post(`/appeals/${appeal.id}/decision`, { accept, note }),
    onSuccess: async () => {
      await cache.invalidateQueries();
      onClose();
    },
  });
  const verb = accept ? "Accept appeal" : "Reject appeal";
  return (
    <Dialog title={verb} onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (note.trim().length < 5) setShort(true);
          else save.mutate();
        }}
      >
        <p>
          {accept
            ? `Fine ${appeal.fine.reference} will be cancelled, and refunded if it was paid.`
            : `Fine ${appeal.fine.reference} stays in force and has to be paid.`}{" "}
          The decision is final.
        </p>
        <Textarea
          label="Explanation for the owner"
          maxLength={500}
          value={note}
          onChange={(e) => {
            setNote(e.target.value);
            setShort(false);
          }}
          error={short ? "Write a short explanation (5 characters or more)" : undefined}
        />
        <ErrorNote error={save.error} />
        <div className="flex gap-3">
          <Button type="submit" kind={accept ? "primary" : "danger"} busy={save.isPending}>
            {verb}
          </Button>
          <Button kind="plain" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
