import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { EvidenceViewer } from "../components/Evidence";
import {
  Button,
  Dialog,
  Empty,
  ErrorNote,
  Facts,
  fieldErrors,
  Input,
  Loading,
  Pager,
  PageTitle,
  Plate,
  Select,
  Status,
  Table,
  Textarea,
} from "../components/ui";
import { api, query } from "../lib/api";
import { useUser } from "../lib/auth";
import { formatDate, formatDateTime, formatMoney } from "../lib/format";
import type { Fine, FineDetail, FineStatus, Page, Payment, ViolationDetail } from "../lib/types";

const SIZE = 20;

export default function Fines() {
  const { role } = useUser();
  const [status, setStatus] = useState<FineStatus | "">("");
  const [reference, setReference] = useState("");
  const [offset, setOffset] = useState(0);
  const fines = useQuery({
    queryKey: ["fines", status, reference, offset],
    queryFn: () =>
      api.get<Page<Fine>>(`/fines${query({ status, reference, limit: SIZE, offset })}`),
    placeholderData: keepPreviousData,
  });
  const items = fines.data?.items ?? [];
  const filtered = Boolean(status || reference);

  if (role === "OWNER") {
    return (
      <>
        <PageTitle>My fines</PageTitle>
        <ErrorNote error={fines.error} retry={() => fines.refetch()} />
        {fines.isPending && <Loading />}
        {fines.data?.total === 0 && (
          <Empty title="You have no fines">
            Fines for vehicles registered to you appear here.{" "}
            <Link to="/vehicles" className="font-semibold text-sign underline">
              Check your vehicles
            </Link>
          </Empty>
        )}
        <ul className="max-w-3xl space-y-3">
          {items.map((fine) => (
            <li key={fine.id}>
              <Link
                to={`/fines/${fine.id}`}
                className="flex flex-wrap items-center justify-between gap-4 rounded-md border border-line bg-white p-4 hover:border-muted"
              >
                <span>
                  <span className="block text-lg font-semibold">
                    {fine.violation.violation_type.name}
                  </span>
                  <span className="block text-muted">
                    {fine.violation.location}, {formatDateTime(fine.violation.detected_at)}
                  </span>
                  <span className="mt-2 block">
                    <Plate number={fine.violation.vehicle?.registration_number} />
                  </span>
                </span>
                <span className="sm:text-right">
                  <span className="block text-xl font-semibold tabular-nums">
                    {formatMoney(fine.amount)}
                  </span>
                  {fine.status === "ISSUED" && (
                    <span className="mb-1 block text-muted">Pay by {formatDate(fine.due_date)}</span>
                  )}
                  <Status value={fine.status} />
                </span>
              </Link>
            </li>
          ))}
        </ul>
        <Pager total={fines.data?.total ?? 0} offset={offset} size={SIZE} onChange={setOffset} />
      </>
    );
  }

  return (
    <>
      <PageTitle>Fines</PageTitle>
      <div className="mb-5 grid max-w-2xl gap-4 sm:grid-cols-2">
        <Input
          label="Find by reference"
          placeholder="TF-2026-000001"
          value={reference}
          onChange={(e) => {
            setReference(e.target.value);
            setOffset(0);
          }}
        />
        <Select
          label="Status"
          value={status}
          onChange={(e) => {
            setStatus(e.target.value as FineStatus | "");
            setOffset(0);
          }}
        >
          <option value="">All</option>
          <option value="ISSUED">Unpaid</option>
          <option value="DISPUTED">Under appeal</option>
          <option value="PAID">Paid</option>
          <option value="CANCELLED">Cancelled</option>
        </Select>
      </div>
      <ErrorNote error={fines.error} retry={() => fines.refetch()} />
      {fines.isPending && <Loading />}
      {fines.data?.total === 0 && (
        <Empty title={filtered ? "No fines match" : "No fines yet"}>
          {filtered
            ? "Enter the full reference, or choose another status."
            : "A fine is created when an officer approves a violation."}
        </Empty>
      )}
      {items.length > 0 && (
        <Table head={["Reference", "Vehicle", "Violation", "Owner", "Amount", "Due", "Status"]}>
          {items.map((fine) => (
            <tr key={fine.id}>
              <td>
                <Link
                  to={`/fines/${fine.id}`}
                  className="font-semibold whitespace-nowrap text-sign underline"
                >
                  {fine.reference}
                </Link>
              </td>
              <td>
                <Plate number={fine.violation.vehicle?.registration_number} />
              </td>
              <td>{fine.violation.violation_type.name}</td>
              <td>{fine.owner.full_name}</td>
              <td className="whitespace-nowrap tabular-nums">{formatMoney(fine.amount)}</td>
              <td className="whitespace-nowrap">{formatDate(fine.due_date)}</td>
              <td>
                <Status value={fine.status} />
              </td>
            </tr>
          ))}
        </Table>
      )}
      <Pager total={fines.data?.total ?? 0} offset={offset} size={SIZE} onChange={setOffset} />
    </>
  );
}

export function FinePage() {
  const { id } = useParams();
  const { role } = useUser();
  const cache = useQueryClient();
  const navigate = useNavigate();
  const [open, setOpen] = useState<"appeal" | "cash" | null>(null);
  const [reminded, setReminded] = useState(false);
  const fine = useQuery({
    queryKey: ["fine", id],
    queryFn: () => api.get<FineDetail>(`/fines/${id}`),
  });
  const violationId = fine.data?.violation.id;
  const violation = useQuery({
    queryKey: ["violation", violationId],
    queryFn: () => api.get<ViolationDetail>(`/violations/${violationId}`),
    enabled: violationId !== undefined,
  });
  const pay = useMutation({
    mutationFn: () => api.post<Payment>("/payments", { fine_id: Number(id) }),
    onSuccess: (payment) => navigate(`/pay/${payment.id}`),
  });
  const remind = useMutation({
    mutationFn: () => api.post(`/fines/${id}/notify`),
    onSuccess: () => setReminded(true),
  });
  const receipt = useMutation({
    mutationFn: async (paymentId: number) => {
      const url = URL.createObjectURL(await api.blob(`/payments/${paymentId}/receipt`));
      const link = document.createElement("a");
      link.href = url;
      link.download = `receipt-${paymentId}.pdf`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 10_000);
    },
  });
  const close = () => {
    setOpen(null);
    cache.invalidateQueries({ queryKey: ["fine", id] });
    cache.invalidateQueries({ queryKey: ["fines"] });
  };

  if (fine.error) return <ErrorNote error={fine.error} retry={() => fine.refetch()} />;
  if (!fine.data) return <Loading rows={6} />;
  const data = fine.data;
  const speed = violation.data?.measurements.speed_kmh;
  const limit = violation.data?.measurements.speed_limit_kmh;

  return (
    <>
      <Link
        to={role === "OWNER" ? "/" : "/fines"}
        className="mb-2 inline-flex min-h-11 items-center font-semibold text-sign underline"
      >
        All fines
      </Link>
      <PageTitle actions={<Status value={data.status} />}>Fine {data.reference}</PageTitle>
      <div className="grid items-start gap-8 xl:grid-cols-[minmax(0,1fr)_24rem]">
        <div className="min-w-0">
          {violation.data ? (
            <EvidenceViewer items={violation.data.evidence} />
          ) : (
            <ErrorNote error={violation.error} retry={() => violation.refetch()} />
          )}
          {data.payments.length > 0 && (
            <section className="mt-8">
              <h2 className="mb-3 text-xl font-semibold">Payments</h2>
              <Table head={["Date", "Reference", "Amount", "Status", "Receipt"]}>
                {data.payments.map((payment) => (
                  <tr key={payment.id}>
                    <td className="whitespace-nowrap">{formatDateTime(payment.created_at)}</td>
                    <td className="break-all">{payment.transaction_reference}</td>
                    <td className="whitespace-nowrap tabular-nums">
                      {formatMoney(payment.amount)}
                    </td>
                    <td>
                      <Status value={payment.status} />
                    </td>
                    <td>
                      {(payment.status === "SUCCESSFUL" || payment.status === "REFUNDED") && (
                        <button
                          type="button"
                          onClick={() => receipt.mutate(payment.id)}
                          className="min-h-11 font-semibold text-sign underline"
                        >
                          Download
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </Table>
              <ErrorNote error={receipt.error} />
            </section>
          )}
        </div>
        <section
          aria-label="Details"
          className="space-y-5 rounded-md bg-white p-5 max-xl:order-first"
        >
          <Plate number={data.violation.vehicle?.registration_number} size="lg" />
          <p className="text-3xl font-semibold tabular-nums">{formatMoney(data.amount)}</p>
          <Facts
            items={[
              ["Violation", data.violation.violation_type.name],
              ...(speed && limit
                ? ([["Speed", `${speed} km/h in a ${limit} km/h zone`]] as [string, string][])
                : []),
              ["Place", data.violation.location],
              ["Time", formatDateTime(data.violation.detected_at)],
              ["Pay by", formatDate(data.due_date)],
              ...(role === "OWNER"
                ? []
                : ([["Owner", data.owner.full_name]] as [string, string][])),
            ]}
          />
          {data.appeal && (
            <div className="rounded-md bg-road p-4">
              <p className="mb-2 flex flex-wrap items-center gap-2 font-semibold">
                Appeal <Status value={data.appeal.status} />
              </p>
              <p className="whitespace-pre-line">{data.appeal.reason}</p>
              {data.appeal.decision_note && (
                <p className="mt-3 border-t border-line pt-3">
                  Decision: {data.appeal.decision_note}
                </p>
              )}
            </div>
          )}
          <ErrorNote error={pay.error ?? remind.error} />
          {role === "OWNER" && (
            <div className="flex flex-wrap gap-3">
              {data.status === "ISSUED" && (
                <Button busy={pay.isPending} onClick={() => pay.mutate()}>
                  Pay fine
                </Button>
              )}
              {!data.appeal && data.status !== "CANCELLED" && (
                <Button kind="plain" onClick={() => setOpen("appeal")}>
                  Appeal
                </Button>
              )}
            </div>
          )}
          {role === "OFFICER" && data.status === "ISSUED" && (
            <div className="flex flex-wrap gap-3">
              <Button onClick={() => setOpen("cash")}>Record cash payment</Button>
              <Button
                kind="plain"
                disabled={reminded}
                busy={remind.isPending}
                onClick={() => remind.mutate()}
              >
                {reminded ? "Reminder sent" : "Send reminder"}
              </Button>
            </div>
          )}
        </section>
      </div>
      {open === "appeal" && <AppealDialog fineId={data.id} onClose={close} />}
      {open === "cash" && <CashDialog fine={data} onClose={close} />}
    </>
  );
}

function AppealDialog({ fineId, onClose }: { fineId: number; onClose: () => void }) {
  const [reason, setReason] = useState("");
  const [short, setShort] = useState(false);
  const submit = useMutation({
    mutationFn: () => api.post("/appeals", { fine_id: fineId, reason }),
    onSuccess: onClose,
  });
  return (
    <Dialog title="Appeal this fine" onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (reason.trim().length < 20) setShort(true);
          else submit.mutate();
        }}
      >
        <p>
          An officer who was not involved in the fine reads your appeal. You do not have to pay
          until it is decided. You can appeal once.
        </p>
        <Textarea
          label="Why is this fine wrong?"
          rows={6}
          maxLength={2000}
          value={reason}
          onChange={(e) => {
            setReason(e.target.value);
            setShort(false);
          }}
          error={short ? "Explain a little more (20 characters or more)" : undefined}
        />
        <ErrorNote error={submit.error} />
        <div className="flex gap-3">
          <Button type="submit" busy={submit.isPending}>
            Send appeal
          </Button>
          <Button kind="plain" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function CashDialog({ fine, onClose }: { fine: Fine; onClose: () => void }) {
  const [receipt, setReceipt] = useState("");
  const save = useMutation({
    mutationFn: () =>
      api.post("/payments/offline", { fine_id: fine.id, receipt_number: receipt }),
    onSuccess: onClose,
  });
  return (
    <Dialog title="Record cash payment" onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <p>
          Confirm that {formatMoney(fine.amount)} was received for {fine.reference}. This marks the
          fine as paid.
        </p>
        <Input
          label="Receipt number"
          value={receipt}
          onChange={(e) => setReceipt(e.target.value)}
          error={
            fieldErrors(save.error).receipt_number &&
            "Use 3 to 30 letters, digits, dashes or slashes"
          }
        />
        <ErrorNote error={save.error} />
        <div className="flex gap-3">
          <Button type="submit" busy={save.isPending}>
            Record payment
          </Button>
          <Button kind="plain" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
