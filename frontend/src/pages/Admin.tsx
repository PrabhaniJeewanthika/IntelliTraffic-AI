import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Button, Dialog, Empty, ErrorNote, fieldErrors, Input, Loading, Pager, PageTitle, Select, Table, Textarea } from "../components/ui";
import { api, query } from "../lib/api";
import { useUser } from "../lib/auth";
import { formatDateTime, formatMoney, humanise } from "../lib/format";
import type { AuditEntry, Camera, FineRule, Page, User, ViolationType, Zone } from "../lib/types";

const SIZE = 20;
const linkButton = "min-h-11 font-semibold text-sign underline";

const read = (event: FormEvent<HTMLFormElement>) => {
  event.preventDefault();
  return Object.fromEntries(new FormData(event.currentTarget)) as Record<string, string>;
};

/** Save, refresh the lists and close the dialog. */
function useSave<T>(save: (value: T) => Promise<unknown>, onClose?: () => void) {
  const cache = useQueryClient();
  return useMutation({
    mutationFn: save,
    onSuccess: async () => {
      await cache.invalidateQueries();
      onClose?.();
    },
  });
}

function Actions({ label, busy, onClose }: { label: string; busy: boolean; onClose: () => void }) {
  return (
    <div className="flex gap-3">
      <Button type="submit" busy={busy}>
        {label}
      </Button>
      <Button kind="plain" onClick={onClose}>
        Cancel
      </Button>
    </div>
  );
}

export function Users() {
  const me = useUser();
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [adding, setAdding] = useState(false);
  const users = useQuery({
    queryKey: ["users", search, offset],
    queryFn: () => api.get<Page<User>>(`/users${query({ q: search, limit: SIZE, offset })}`),
  });
  const change = useSave(({ id, is_active }: { id: number; is_active: boolean }) =>
    api.patch(`/users/${id}`, { is_active }),
  );
  return (
    <>
      <PageTitle actions={<Button onClick={() => setAdding(true)}>Add user</Button>}>
        Users
      </PageTitle>
      <div className="mb-5 max-w-sm">
        <Input
          label="Search by name or email"
          type="search"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setOffset(0);
          }}
        />
      </div>
      <ErrorNote error={users.error ?? change.error} />
      {users.isPending && <Loading />}
      {users.data?.total === 0 && <Empty title="No users match" />}
      {Boolean(users.data?.total) && (
        <Table head={["Name", "Role", "Created", "Access", ""]}>
          {users.data?.items.map((user) => (
            <tr key={user.id}>
              <td>
                <span className="font-medium">{user.full_name}</span>
                <span className="block text-sm text-muted">{user.email}</span>
              </td>
              <td>{humanise(user.role)}</td>
              <td className="whitespace-nowrap">{formatDateTime(user.created_at)}</td>
              <td>{user.is_active ? "Active" : "Disabled"}</td>
              <td>
                {user.id !== me.id && (
                  <Button
                    kind={user.is_active ? "danger" : "plain"}
                    onClick={() => change.mutate({ id: user.id, is_active: !user.is_active })}
                  >
                    {user.is_active ? "Disable" : "Enable"}
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </Table>
      )}
      <Pager total={users.data?.total ?? 0} offset={offset} size={SIZE} onChange={setOffset} />
      {adding && <AddUser onClose={() => setAdding(false)} />}
    </>
  );
}

function AddUser({ onClose }: { onClose: () => void }) {
  const save = useSave((body: Record<string, string>) => api.post("/users", body), onClose);
  const errors = fieldErrors(save.error);
  return (
    <Dialog title="Add a user" onClose={onClose}>
      <form noValidate className="space-y-4" onSubmit={(e) => save.mutate(read(e))}>
        <Input label="Full name" name="full_name" error={errors.full_name} />
        <Input label="Email" name="email" type="email" autoComplete="off" error={errors.email} />
        <Select label="Role" name="role" defaultValue="OFFICER">
          <option value="OFFICER">Police officer</option>
          <option value="ADMIN">Administrator</option>
          <option value="OWNER">Vehicle owner</option>
        </Select>
        <Input
          label="First password"
          name="password"
          type="password"
          autoComplete="new-password"
          hint="At least 12 characters"
          error={errors.password}
        />
        <ErrorNote error={save.error} />
        <Actions label="Add user" busy={save.isPending} onClose={onClose} />
      </form>
    </Dialog>
  );
}

export function Rules() {
  const [editing, setEditing] = useState<FineRule | null>(null);
  const [adding, setAdding] = useState(false);
  const types = useQuery({
    queryKey: ["types"],
    queryFn: () => api.get<ViolationType[]>("/violation-types"),
  });
  const rules = useQuery({
    queryKey: ["rules"],
    queryFn: () => api.get<FineRule[]>("/fine-rules"),
  });
  const toggle = useSave((type: ViolationType) =>
    api.patch(`/violation-types/${type.id}`, { is_enabled: !type.is_enabled }),
  );
  if (rules.isPending || types.isPending) return <Loading />;
  return (
    <>
      <PageTitle actions={<Button onClick={() => setAdding(true)}>Add rule</Button>}>
        Fine rules
      </PageTitle>
      <p className="mb-5 max-w-prose">
        The first amounts are placeholders. Replace them with the amounts approved by the authority.
        A change only affects new fines.
      </p>
      <ErrorNote error={rules.error ?? types.error ?? toggle.error} />
      <Table head={["Violation", "Applies from", "Amount", "Used", ""]}>
        {rules.data?.map((rule) => (
          <tr key={rule.id}>
            <td className="font-medium">{rule.violation_type.name}</td>
            <td>
              {rule.min_excess_kmh ? `${rule.min_excess_kmh} km/h over the limit` : "Always"}
            </td>
            <td className="whitespace-nowrap tabular-nums">{formatMoney(rule.amount)}</td>
            <td>{rule.is_active ? "Yes" : "No"}</td>
            <td>
              <button type="button" className={linkButton} onClick={() => setEditing(rule)}>
                Edit<span className="sr-only"> {rule.violation_type.name}</span>
              </button>
            </td>
          </tr>
        ))}
      </Table>
      <h2 className="mt-10 mb-3 text-xl font-semibold">Detection</h2>
      <ul className="grid gap-x-8 sm:grid-cols-2">
        {types.data?.map((type) => (
          <li key={type.id}>
            <label className="flex min-h-11 items-center gap-3">
              <input
                type="checkbox"
                className="size-5 accent-sign"
                checked={type.is_enabled}
                onChange={() => toggle.mutate(type)}
              />
              {type.name}
            </label>
          </li>
        ))}
      </ul>
      {(editing || adding) && (
        <RuleDialog
          rule={editing}
          types={types.data ?? []}
          onClose={() => {
            setEditing(null);
            setAdding(false);
          }}
        />
      )}
    </>
  );
}

function RuleDialog({
  rule,
  types,
  onClose,
}: {
  rule: FineRule | null;
  types: ViolationType[];
  onClose: () => void;
}) {
  const save = useSave(
    (v: Record<string, string>) =>
      rule
        ? api.patch(`/fine-rules/${rule.id}`, { amount: v.amount, is_active: v.is_active === "on" })
        : api.post("/fine-rules", {
            violation_type_id: Number(v.violation_type_id),
            min_excess_kmh: Number(v.min_excess_kmh || 0),
            amount: v.amount,
          }),
    onClose,
  );
  return (
    <Dialog
      title={rule ? `Edit rule for ${rule.violation_type.name.toLowerCase()}` : "Add a fine rule"}
      onClose={onClose}
    >
      <form noValidate className="space-y-4" onSubmit={(e) => save.mutate(read(e))}>
        {!rule && (
          <>
            <Select label="Violation" name="violation_type_id">
              {types.map((type) => (
                <option key={type.id} value={type.id}>
                  {type.name}
                </option>
              ))}
            </Select>
            <Input
              label="From km/h over the limit"
              name="min_excess_kmh"
              type="number"
              min={0}
              defaultValue={0}
              hint="Only for speeding. Use 0 for all other violations."
              error={fieldErrors(save.error).min_excess_kmh}
            />
          </>
        )}
        <Input
          label="Amount in rupees"
          name="amount"
          inputMode="decimal"
          defaultValue={rule?.amount}
          error={fieldErrors(save.error).amount && "Enter an amount, for example 3000.00"}
        />
        {rule && (
          <label className="flex min-h-11 items-center gap-3">
            <input
              type="checkbox"
              name="is_active"
              className="size-5 accent-sign"
              defaultChecked={rule.is_active}
            />
            Use this rule for new fines
          </label>
        )}
        <ErrorNote error={save.error} />
        <Actions label="Save rule" busy={save.isPending} onClose={onClose} />
      </form>
    </Dialog>
  );
}

export function Cameras() {
  const [camera, setCamera] = useState<Camera | "new" | null>(null);
  const [zone, setZone] = useState<Zone | "new" | null>(null);
  const cameras = useQuery({
    queryKey: ["cameras"],
    queryFn: () => api.get<Camera[]>("/cameras"),
  });
  const zones = useQuery({ queryKey: ["zones"], queryFn: () => api.get<Zone[]>("/road-zones") });
  if (cameras.isPending || zones.isPending) return <Loading />;
  const noZones = zones.data?.length === 0;
  return (
    <>
      <PageTitle
        actions={
          <Button disabled={noZones} onClick={() => setCamera("new")}>
            Add camera
          </Button>
        }
      >
        Cameras
      </PageTitle>
      <ErrorNote error={cameras.error ?? zones.error} />
      {cameras.data?.length === 0 ? (
        <Empty title="No cameras yet">
          {noZones ? "Add a road zone first, then its cameras." : "Add the first camera."}
        </Empty>
      ) : (
        <Table head={["Camera", "Location", "Road zone", "State", ""]}>
          {cameras.data?.map((item) => (
            <tr key={item.id}>
              <td className="font-medium whitespace-nowrap">{item.code}</td>
              <td>{item.location}</td>
              <td>{item.road_zone.name}</td>
              <td>{item.is_active ? "On" : "Off"}</td>
              <td>
                <button type="button" className={linkButton} onClick={() => setCamera(item)}>
                  Edit<span className="sr-only"> {item.code}</span>
                </button>
              </td>
            </tr>
          ))}
        </Table>
      )}
      <div className="mt-10 mb-3 flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-xl font-semibold">Road zones</h2>
        <Button kind="plain" onClick={() => setZone("new")}>
          Add road zone
        </Button>
      </div>
      <Table head={["Name", "Speed limit", ""]}>
        {zones.data?.map((item) => (
          <tr key={item.id}>
            <td className="font-medium">{item.name}</td>
            <td>{item.speed_limit_kmh} km/h</td>
            <td>
              <button type="button" className={linkButton} onClick={() => setZone(item)}>
                Edit<span className="sr-only"> {item.name}</span>
              </button>
            </td>
          </tr>
        ))}
      </Table>
      {zone && <ZoneDialog zone={zone === "new" ? null : zone} onClose={() => setZone(null)} />}
      {camera && (
        <CameraDialog
          camera={camera === "new" ? null : camera}
          zones={zones.data ?? []}
          onClose={() => setCamera(null)}
        />
      )}
    </>
  );
}

function ZoneDialog({ zone, onClose }: { zone: Zone | null; onClose: () => void }) {
  const save = useSave((v: Record<string, string>) => {
    const body = { name: v.name, speed_limit_kmh: Number(v.speed_limit_kmh) };
    return zone ? api.put(`/road-zones/${zone.id}`, body) : api.post("/road-zones", body);
  }, onClose);
  const errors = fieldErrors(save.error);
  return (
    <Dialog title={zone ? "Edit road zone" : "Add a road zone"} onClose={onClose}>
      <form noValidate className="space-y-4" onSubmit={(e) => save.mutate(read(e))}>
        <Input label="Name" name="name" defaultValue={zone?.name} error={errors.name} />
        <Input
          label="Speed limit in km/h"
          name="speed_limit_kmh"
          type="number"
          defaultValue={zone?.speed_limit_kmh ?? 50}
          error={errors.speed_limit_kmh}
        />
        <ErrorNote error={save.error} />
        <Actions label="Save road zone" busy={save.isPending} onClose={onClose} />
      </form>
    </Dialog>
  );
}

function CameraDialog({
  camera,
  zones,
  onClose,
}: {
  camera: Camera | null;
  zones: Zone[];
  onClose: () => void;
}) {
  const [broken, setBroken] = useState(false);
  const save = useSave(({ scene, ...v }: Record<string, unknown>) => {
    const body = { ...v, scene };
    return camera ? api.put(`/cameras/${camera.id}`, body) : api.post("/cameras", body);
  }, onClose);
  const errors = fieldErrors(save.error);
  const sceneErrors = Object.entries(errors)
    .filter(([field]) => field.startsWith("scene"))
    .map(([field, message]) => `${field.replace("scene.", "")}: ${message}`)
    .join(". ");
  const submit = (event: FormEvent<HTMLFormElement>) => {
    const v = read(event);
    let scene: unknown;
    try {
      scene = JSON.parse(v.scene || "{}");
    } catch {
      setBroken(true);
      return;
    }
    save.mutate({
      code: v.code?.toUpperCase(),
      location: v.location,
      latitude: v.latitude ? Number(v.latitude) : null,
      longitude: v.longitude ? Number(v.longitude) : null,
      road_zone_id: Number(v.road_zone_id),
      is_active: v.is_active === "on",
      scene,
    });
  };
  return (
    <Dialog title={camera ? `Edit ${camera.code}` : "Add a camera"} onClose={onClose} wide>
      <form noValidate className="space-y-4" onSubmit={submit}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Input
            label="Code"
            name="code"
            placeholder="CAM-001"
            defaultValue={camera?.code}
            error={errors.code && "Use 3 to 20 letters, digits or dashes"}
          />
          <Select label="Road zone" name="road_zone_id" defaultValue={camera?.road_zone.id}>
            {zones.map((zone) => (
              <option key={zone.id} value={zone.id}>
                {zone.name}, {zone.speed_limit_kmh} km/h
              </option>
            ))}
          </Select>
        </div>
        <Input
          label="Location"
          name="location"
          defaultValue={camera?.location}
          error={errors.location}
        />
        <div className="grid gap-4 sm:grid-cols-2">
          <Input
            label="Latitude (optional)"
            name="latitude"
            inputMode="decimal"
            defaultValue={camera?.latitude ?? ""}
            error={errors.latitude}
          />
          <Input
            label="Longitude (optional)"
            name="longitude"
            inputMode="decimal"
            defaultValue={camera?.longitude ?? ""}
            error={errors.longitude}
          />
        </div>
        <Textarea
          label="Scene (JSON)"
          name="scene"
          rows={10}
          spellCheck={false}
          className="font-mono text-sm"
          defaultValue={JSON.stringify(camera?.scene ?? {}, null, 2)}
          onChange={() => setBroken(false)}
          hint="Calibration, stop line, traffic light, direction and zones. See docs/CAMERA_SETUP.md."
          error={broken ? "This is not valid JSON. Check commas and brackets." : sceneErrors || undefined}
        />
        <label className="flex min-h-11 items-center gap-3">
          <input
            type="checkbox"
            name="is_active"
            className="size-5 accent-sign"
            defaultChecked={camera?.is_active ?? true}
          />
          Camera is on
        </label>
        <ErrorNote error={save.error} />
        <Actions label="Save camera" busy={save.isPending} onClose={onClose} />
      </form>
    </Dialog>
  );
}

export function Audit() {
  const [offset, setOffset] = useState(0);
  const [action, setAction] = useState("");
  const log = useQuery({
    queryKey: ["audit", action, offset],
    queryFn: () => api.get<Page<AuditEntry>>(`/audit-logs${query({ action, limit: SIZE, offset })}`),
  });
  const check = useMutation({
    mutationFn: () =>
      api.get<{ intact: boolean; entries_checked: number; first_broken: number | null }>(
        "/audit-logs/verify",
      ),
  });
  return (
    <>
      <PageTitle
        actions={
          <Button kind="plain" busy={check.isPending} onClick={() => check.mutate()}>
            Check for tampering
          </Button>
        }
      >
        Audit log
      </PageTitle>
      <div aria-live="polite">
        {check.data && (
          <p
            className={`mb-5 rounded-md border-l-4 bg-white p-4 font-medium ${check.data.intact ? "border-go" : "border-stop"}`}
          >
            {check.data.intact
              ? `All ${check.data.entries_checked} entries are unchanged.`
              : `The log was changed at entry ${check.data.first_broken}. Entries before it are fine.`}
          </p>
        )}
      </div>
      <div className="mb-5 max-w-xs">
        <Select
          label="Show"
          value={action}
          onChange={(e) => {
            setAction(e.target.value);
            setOffset(0);
          }}
        >
          <option value="">Everything</option>
          <option value="violation.">Violations</option>
          <option value="fine">Fines and rules</option>
          <option value="payment.">Payments</option>
          <option value="appeal.">Appeals</option>
          <option value="evidence.">Evidence access</option>
          <option value="auth.">Sign-ins</option>
          <option value="camera.">Cameras</option>
        </Select>
      </div>
      <ErrorNote error={log.error ?? check.error} />
      {log.isPending && <Loading />}
      <Table head={["Entry", "Time", "User", "Action", "Subject", "Details"]}>
        {log.data?.items.map((entry) => (
          <tr key={entry.sequence} className="align-top">
            <td className="tabular-nums">{entry.sequence}</td>
            <td className="whitespace-nowrap">{formatDateTime(entry.created_at)}</td>
            <td>{entry.actor_id ? `User ${entry.actor_id}` : "System"}</td>
            <td className="whitespace-nowrap">{humanise(entry.action)}</td>
            <td className="whitespace-nowrap">
              {humanise(entry.entity)} {entry.entity_id}
            </td>
            <td className="max-w-md text-sm break-all">{entry.details !== "{}" && entry.details}</td>
          </tr>
        ))}
      </Table>
      <Pager total={log.data?.total ?? 0} offset={offset} size={SIZE} onChange={setOffset} />
    </>
  );
}
