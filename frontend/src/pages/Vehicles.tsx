import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Button, Dialog, Empty, ErrorNote, fieldErrors, Input, Loading, Pager, PageTitle, Plate, Select, Status, Table } from "../components/ui";
import { api, query } from "../lib/api";
import { useUser } from "../lib/auth";
import { formatDate, humanise } from "../lib/format";
import type { Claim, ClaimStatus, Page } from "../lib/types";

const SIZE = 20;
const TYPES = ["CAR", "MOTORCYCLE", "THREE_WHEELER", "BUS", "TRUCK", "BICYCLE"];

export default function Vehicles() {
  const isOwner = useUser().role === "OWNER";
  const cache = useQueryClient();
  const [status, setStatus] = useState<ClaimStatus | "">(isOwner ? "" : "PENDING");
  const [offset, setOffset] = useState(0);
  const [adding, setAdding] = useState(false);
  const claims = useQuery({
    queryKey: ["vehicles", status, offset],
    queryFn: () => api.get<Page<Claim>>(`/vehicles${query({ status, limit: SIZE, offset })}`),
  });
  const decide = useMutation({
    mutationFn: ({ id, approve }: { id: number; approve: boolean }) =>
      api.post(`/vehicles/claims/${id}/decision`, { approve }),
    onSuccess: () => cache.invalidateQueries({ queryKey: ["vehicles"] }),
  });
  const items = claims.data?.items ?? [];
  return (
    <>
      <PageTitle
        actions={isOwner && <Button onClick={() => setAdding(true)}>Add vehicle</Button>}
      >
        {isOwner ? "My vehicles" : "Vehicle ownership"}
      </PageTitle>
      {!isOwner && (
        <div className="mb-5 max-w-xs">
          <Select
            label="Show"
            value={status}
            onChange={(e) => {
              setStatus(e.target.value as ClaimStatus | "");
              setOffset(0);
            }}
          >
            <option value="PENDING">Waiting for verification</option>
            <option value="VERIFIED">Verified</option>
            <option value="REJECTED">Rejected</option>
            <option value="">All</option>
          </Select>
        </div>
      )}
      <ErrorNote error={claims.error} retry={() => claims.refetch()} />
      <ErrorNote error={decide.error} />
      {claims.isPending && <Loading />}
      {claims.data?.total === 0 && (
        <Empty title={isOwner ? "You have not added a vehicle" : "No requests here"}>
          {isOwner && "Add your vehicle to see its fines. An officer checks the ownership first."}
        </Empty>
      )}
      {items.length > 0 && (
        <Table head={["Number", "Type", isOwner ? "Added" : "Owner", "Status", ...(isOwner ? [] : ["Decision"])]}>
          {items.map((claim) => (
            <tr key={claim.id}>
              <td>
                <Plate number={claim.vehicle.registration_number} />
              </td>
              <td>{humanise(claim.vehicle.vehicle_type)}</td>
              <td>
                {isOwner ? (
                  formatDate(claim.created_at)
                ) : (
                  <>
                    {claim.user.full_name}
                    <span className="block text-sm text-muted">{claim.user.email}</span>
                  </>
                )}
              </td>
              <td>
                <Status value={claim.status} />
              </td>
              {!isOwner && (
                <td>
                  {claim.status === "PENDING" && (
                    <span className="flex gap-2">
                      <Button
                        busy={decide.isPending}
                        onClick={() => decide.mutate({ id: claim.id, approve: true })}
                      >
                        Verify
                      </Button>
                      <Button
                        kind="danger"
                        busy={decide.isPending}
                        onClick={() => decide.mutate({ id: claim.id, approve: false })}
                      >
                        Reject
                      </Button>
                    </span>
                  )}
                </td>
              )}
            </tr>
          ))}
        </Table>
      )}
      <Pager total={claims.data?.total ?? 0} offset={offset} size={SIZE} onChange={setOffset} />
      {adding && <AddVehicle onClose={() => setAdding(false)} />}
    </>
  );
}

function AddVehicle({ onClose }: { onClose: () => void }) {
  const cache = useQueryClient();
  const [number, setNumber] = useState("");
  const [type, setType] = useState("CAR");
  const add = useMutation({
    mutationFn: () =>
      api.post<Claim>("/vehicles", { registration_number: number, vehicle_type: type }),
    onSuccess: () => {
      cache.invalidateQueries({ queryKey: ["vehicles"] });
      onClose();
    },
  });
  return (
    <Dialog title="Add a vehicle" onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          add.mutate();
        }}
      >
        <Input
          label="Registration number"
          placeholder="WP ABC-1234"
          autoComplete="off"
          maxLength={20}
          value={number}
          onChange={(e) => {
            setNumber(e.target.value.toUpperCase());
            add.reset();
          }}
          error={fieldErrors(add.error).registration_number}
        />
        <Select label="Vehicle type" value={type} onChange={(e) => setType(e.target.value)}>
          {TYPES.map((value) => (
            <option key={value} value={value}>
              {humanise(value)}
            </option>
          ))}
        </Select>
        <ErrorNote error={add.error} />
        <div className="flex gap-3">
          <Button type="submit" busy={add.isPending}>
            Add vehicle
          </Button>
          <Button kind="plain" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
