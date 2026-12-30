import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router";
import { Button, ErrorNote, Facts, Loading, PageTitle, Status } from "../components/ui";
import { api } from "../lib/api";
import { formatMoney } from "../lib/format";
import type { Payment } from "../lib/types";

/** Stands in for a payment provider's page. It never asks for card details. */
export default function Pay() {
  const { id } = useParams();
  const cache = useQueryClient();
  const navigate = useNavigate();
  const payment = useQuery({
    queryKey: ["payment", id],
    queryFn: () => api.get<Payment>(`/payments/${id}`),
  });
  const finish = useMutation({
    mutationFn: (outcome: "SUCCESSFUL" | "FAILED") =>
      api.post<Payment>(`/payments/${id}/simulate`, { outcome }),
    onSuccess: (result) => {
      cache.setQueryData(["payment", id], result);
      for (const key of ["fine", "fines", "notifications"]) {
        cache.invalidateQueries({ queryKey: [key] });
      }
    },
  });
  if (payment.error) return <ErrorNote error={payment.error} retry={() => payment.refetch()} />;
  if (!payment.data) return <Loading rows={3} />;
  const data = payment.data;
  const pending = data.status === "PENDING";
  return (
    <div className="max-w-lg">
      <PageTitle>{pending ? "Payment simulator" : "Payment result"}</PageTitle>
      <div className="space-y-5 rounded-md bg-white p-6">
        <Facts
          items={[
            ["Amount", formatMoney(data.amount)],
            ["Reference", data.transaction_reference],
            ["Status", <Status key="s" value={data.status} />],
          ]}
        />
        {pending && (
          <>
            <p>
              No real money moves here. Choose how the payment provider should answer. The server
              checks the provider's signed message before it changes the fine.
            </p>
            <div className="flex flex-wrap gap-3">
              <Button busy={finish.isPending} onClick={() => finish.mutate("SUCCESSFUL")}>
                Simulate success
              </Button>
              <Button kind="plain" busy={finish.isPending} onClick={() => finish.mutate("FAILED")}>
                Simulate failure
              </Button>
            </div>
          </>
        )}
        {data.status === "FAILED" && <p>Nothing was charged. You can try again from the fine.</p>}
        <ErrorNote error={finish.error} />
        <Button
          kind={pending ? "plain" : "primary"}
          onClick={() => navigate(`/fines/${data.fine_id}`)}
        >
          Back to the fine
        </Button>
      </div>
    </div>
  );
}
