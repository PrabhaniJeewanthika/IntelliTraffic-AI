import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { ErrorNote, Loading, PageTitle, Table } from "../components/ui";
import { api } from "../lib/api";
import { useUser } from "../lib/auth";
import { formatDate, formatMoney } from "../lib/format";
import type { Summary } from "../lib/types";

export default function Overview() {
  const { role } = useUser();
  const report = useQuery({
    queryKey: ["summary"],
    queryFn: () => api.get<Summary>("/reports/summary"),
    refetchInterval: 15_000,
  });
  if (report.error) return <ErrorNote error={report.error} retry={() => report.refetch()} />;
  if (!report.data) return <Loading rows={6} />;
  const data = report.data;
  const pending = data.reviews.PENDING ?? 0;
  const busiest = Math.max(...data.by_type.map((t) => t.count), 1);
  const peak = Math.max(...data.by_day.map((d) => d.count), 1);
  const reviewed = (data.reviews.APPROVED ?? 0) + (data.reviews.REJECTED ?? 0);

  return (
    <>
      <PageTitle>Overview</PageTitle>
      <section className="mb-8 rounded-md border-l-8 border-plate bg-white p-5">
        <p className="text-2xl font-semibold">
          {pending === 0
            ? "Every detected violation has been reviewed."
            : `${pending} ${pending === 1 ? "violation is" : "violations are"} waiting for an officer.`}
        </p>
        <p className="mt-1 text-muted">
          {data.open_appeals} open {data.open_appeals === 1 ? "appeal" : "appeals"} and{" "}
          {data.active_jobs} {data.active_jobs === 1 ? "video" : "videos"} in processing.
        </p>
        {role === "OFFICER" && pending > 0 && (
          <Link
            to="/review"
            className="mt-4 inline-flex min-h-11 items-center rounded-md bg-sign px-4 font-semibold text-white hover:bg-sign-deep"
          >
            Review violations
          </Link>
        )}
      </section>

      <dl className="mb-10 grid gap-x-10 gap-y-5 sm:grid-cols-2 xl:grid-cols-4">
        {[
          ["Detected violations", data.violations_total],
          ["Rejected by officers", `${data.reviews.REJECTED ?? 0} of ${reviewed} reviewed`],
          ["Fines paid", formatMoney(data.amount_paid)],
          ["Fines outstanding", formatMoney(data.amount_outstanding)],
        ].map(([label, value]) => (
          <div key={label} className="border-t-2 border-ink pt-2">
            <dt className="text-muted">{label}</dt>
            <dd className="text-2xl font-semibold tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>

      <div className="grid gap-10 xl:grid-cols-2">
        <section>
          <h2 className="mb-3 text-xl font-semibold">By type</h2>
          <ul className="space-y-3">
            {data.by_type.map((type) => (
              <li key={type.code}>
                <div className="flex justify-between gap-4">
                  <span>{type.name}</span>
                  <span className="font-semibold tabular-nums">{type.count}</span>
                </div>
                <div className="mt-1 h-2 rounded-sm bg-line">
                  <div
                    className="h-full rounded-sm bg-sign"
                    style={{ width: `${(type.count / busiest) * 100}%` }}
                  />
                </div>
              </li>
            ))}
          </ul>
        </section>
        <section>
          <h2 className="mb-3 text-xl font-semibold">Last 14 days</h2>
          <ol className="flex h-48 items-end gap-1.5 border-b border-muted">
            {data.by_day.map((day) => (
              <li
                key={day.day}
                title={`${formatDate(day.day)}: ${day.count}`}
                className="flex h-full flex-1 flex-col justify-end text-center text-sm"
              >
                <span className="sr-only">{formatDate(day.day)}: </span>
                {day.count > 0 && <span className="tabular-nums">{day.count}</span>}
                <span
                  className="block rounded-t-sm bg-sign"
                  style={{ height: `${(day.count / peak) * 85}%` }}
                />
              </li>
            ))}
          </ol>
          <p className="mt-1 flex justify-between text-sm text-muted">
            <span>{formatDate(data.by_day[0]?.day ?? "")}</span>
            <span>Today</span>
          </p>
          <h2 className="mt-8 mb-3 text-xl font-semibold">Cameras</h2>
          <Table head={["Camera", "Location", "State", "Violations"]}>
            {data.by_camera.map((camera) => (
              <tr key={camera.code}>
                <td className="font-medium whitespace-nowrap">{camera.code}</td>
                <td>{camera.location}</td>
                <td>{camera.is_active ? "On" : "Off"}</td>
                <td className="tabular-nums">{camera.violations}</td>
              </tr>
            ))}
          </Table>
        </section>
      </div>
    </>
  );
}
