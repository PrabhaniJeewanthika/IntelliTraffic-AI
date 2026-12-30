import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { EvidenceViewer } from "../components/Evidence";
import {
  Button,
  Empty,
  ErrorNote,
  Facts,
  Input,
  Loading,
  Pager,
  PageTitle,
  Plate,
  Select,
  Status,
  Textarea,
} from "../components/ui";
import { api, query } from "../lib/api";
import { formatDateTime, formatPercent, humanise } from "../lib/format";
import type { Page, ReviewStatus, Violation, ViolationDetail } from "../lib/types";

const SIZE = 20;

export default function Review() {
  const { id } = useParams();
  const [status, setStatus] = useState<ReviewStatus | "">("PENDING");
  const [offset, setOffset] = useState(0);
  const list = useQuery({
    queryKey: ["violations", status, offset],
    queryFn: () =>
      api.get<Page<Violation>>(
        `/violations${query({ review_status: status, limit: SIZE, offset })}`,
      ),
    placeholderData: keepPreviousData,
  });
  const items = list.data?.items ?? [];
  const current = id ? Number(id) : items[0]?.id;

  return (
    <>
      <PageTitle>Review violations</PageTitle>
      <div className="grid items-start gap-8 xl:grid-cols-[21rem_minmax(0,1fr)]">
        <section aria-label="Queue" className={id ? "max-xl:hidden" : ""}>
          <Select
            label="Show"
            value={status}
            onChange={(e) => {
              setStatus(e.target.value as ReviewStatus | "");
              setOffset(0);
            }}
          >
            <option value="PENDING">Waiting for review</option>
            <option value="APPROVED">Approved</option>
            <option value="REJECTED">Rejected</option>
            <option value="">All</option>
          </Select>
          <div className="mt-4">
            <ErrorNote error={list.error} retry={() => list.refetch()} />
            {list.isPending && <Loading />}
            {list.data && items.length === 0 && (
              <Empty title={status === "PENDING" ? "Nothing to review" : "No violations here"}>
                New violations appear after a video has been processed.{" "}
                <Link to="/videos" className="font-semibold text-sign underline">
                  Upload a video
                </Link>
              </Empty>
            )}
            <ul className="space-y-2">
              {items.map((item) => (
                <li key={item.id}>
                  <Link
                    to={`/review/${item.id}`}
                    aria-current={item.id === current || undefined}
                    className="block rounded-md border border-line bg-white p-3 hover:border-muted aria-[current=true]:border-sign aria-[current=true]:ring-1 aria-[current=true]:ring-sign"
                  >
                    <span className="flex items-start justify-between gap-2">
                      <span className="font-semibold">{item.violation_type.name}</span>
                      <Plate number={item.vehicle?.registration_number ?? item.plate_text} />
                    </span>
                    <span className="mt-1 block text-sm text-muted">
                      {formatDateTime(item.detected_at)}
                    </span>
                    {item.identification_status !== "REGISTERED" && (
                      <span className="mt-2 block">
                        <Status value={item.identification_status} />
                      </span>
                    )}
                  </Link>
                </li>
              ))}
            </ul>
            <Pager total={list.data?.total ?? 0} offset={offset} size={SIZE} onChange={setOffset} />
          </div>
        </section>
        {current && (
          <div className={id ? "" : "max-xl:hidden"}>
            <Link
              to="/review"
              className="mb-3 inline-flex min-h-11 items-center font-semibold text-sign underline xl:hidden"
            >
              Back to the list
            </Link>
            <Case key={current} id={current} />
          </div>
        )}
      </div>
    </>
  );
}

const measurementNames: Record<string, [string, string]> = {
  speed_kmh: ["Measured speed", "km/h"],
  speed_limit_kmh: ["Speed limit", "km/h"],
  tolerance_kmh: ["Tolerance", "km/h"],
  fit_error_m: ["Measuring error", "m"],
  calibration_error_m: ["Calibration error", "m"],
  red_for_seconds: ["Light was red for", "s"],
  angle_from_permitted_deg: ["Angle to allowed direction", "°"],
  stopped_seconds: ["Stopped for", "s"],
  allowed_seconds: ["Allowed stop", "s"],
};

function Case({ id }: { id: number }) {
  const cache = useQueryClient();
  const navigate = useNavigate();
  const violation = useQuery({
    queryKey: ["violation", id],
    queryFn: () => api.get<ViolationDetail>(`/violations/${id}`),
  });
  const [number, setNumber] = useState("");
  const [note, setNote] = useState("");
  const [missing, setMissing] = useState(false);
  const review = useMutation({
    mutationFn: (decision: "APPROVE" | "REJECT") =>
      api.post<{ fine_id: number | null }>(`/violations/${id}/review`, {
        decision,
        note: note.trim() || null,
        registration_number: decision === "APPROVE" ? number.trim() || null : null,
      }),
    onSuccess: async ({ fine_id }) => {
      await cache.invalidateQueries();
      navigate(fine_id ? `/fines/${fine_id}` : "/review");
    },
  });

  if (violation.error) {
    return <ErrorNote error={violation.error} retry={() => violation.refetch()} />;
  }
  if (!violation.data) return <Loading rows={5} />;
  const item = violation.data;
  const certain = item.identification_status === "REGISTERED";

  const reject = () => {
    if (note.trim().length < 5) setMissing(true);
    else review.mutate("REJECT");
  };

  return (
    <article className="grid items-start gap-6 2xl:grid-cols-[minmax(0,1fr)_22rem] 2xl:grid-rows-[auto_1fr] 2xl:gap-x-8">
      <div className="min-w-0">
        <EvidenceViewer items={item.evidence} />
      </div>
      <section aria-label="Decision" className="space-y-5 2xl:row-span-2">
        <h2 className="text-2xl font-semibold">{item.violation_type.name}</h2>
        <div>
          <Plate number={item.vehicle?.registration_number ?? item.plate_text} size="lg" />
          <p className="mt-3 flex flex-wrap items-center gap-2">
            <Status value={item.identification_status} />
            {item.plate_confidence !== null && (
              <span className="text-muted">Read with {formatPercent(item.plate_confidence)}</span>
            )}
          </p>
          {item.identification_note && <p className="mt-2">{item.identification_note}</p>}
        </div>
        {item.review_status === "PENDING" ? (
          <form className="space-y-4" onSubmit={(e) => e.preventDefault()}>
            <Input
              label={certain ? "Correct the number (only if it is wrong)" : "Number in the evidence"}
              placeholder="WP ABC-1234"
              autoComplete="off"
              maxLength={20}
              value={number}
              onChange={(e) => setNumber(e.target.value.toUpperCase())}
              hint={
                certain
                  ? undefined
                  : "Needed to approve. If you cannot read it with certainty, reject the violation."
              }
            />
            <Textarea
              label="Note"
              rows={3}
              maxLength={500}
              value={note}
              onChange={(e) => {
                setNote(e.target.value);
                setMissing(false);
              }}
              hint="Needed to reject"
              error={missing ? "Write a short reason for rejecting (5 characters or more)" : undefined}
            />
            <ErrorNote error={review.error} />
            <div className="flex flex-wrap gap-3">
              <Button busy={review.isPending} onClick={() => review.mutate("APPROVE")}>
                Approve and issue fine
              </Button>
              <Button kind="danger" busy={review.isPending} onClick={reject}>
                Reject
              </Button>
            </div>
          </form>
        ) : (
          <div className="rounded-md bg-white p-4">
            <Status value={item.review_status} />
            {item.reviewed_at && (
              <p className="mt-2 text-muted">{formatDateTime(item.reviewed_at)}</p>
            )}
            {item.review_note && <p className="mt-2">{item.review_note}</p>}
          </div>
        )}
      </section>
      <div className="rounded-md bg-white p-5">
        <Facts
          items={[
            ["Time", formatDateTime(item.detected_at)],
            ["Place", `${item.location} (${item.camera.code})`],
            ["Vehicle seen", humanise(item.detected_vehicle_type)],
            ...Object.entries(item.measurements).map(([key, value]): [string, string] => {
              const [name, unit] = measurementNames[key] ?? [humanise(key), ""];
              return [name, `${value} ${unit}`];
            }),
            ["AI confidence", formatPercent(item.confidence_score)],
            ["Detection model", item.model_info.detector ?? "Not recorded"],
          ]}
        />
      </div>
    </article>
  );
}
