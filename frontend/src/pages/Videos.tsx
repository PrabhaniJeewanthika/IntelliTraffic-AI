import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Button, Dialog, Empty, ErrorNote, Input, Loading, Pager, PageTitle, Select, Status } from "../components/ui";
import { api } from "../lib/api";
import { formatDateTime, humanise } from "../lib/format";
import type { Camera, Job, Page } from "../lib/types";

const SIZE = 10;

export default function Videos() {
  const [adding, setAdding] = useState(false);
  const [offset, setOffset] = useState(0);
  const jobs = useQuery({
    queryKey: ["jobs", offset],
    queryFn: () => api.get<Page<Job>>(`/ai/jobs?limit=${SIZE}&offset=${offset}`),
    refetchInterval: ({ state }) =>
      state.data?.items.some((j) => j.status === "QUEUED" || j.status === "PROCESSING")
        ? 2000
        : 20_000,
  });
  return (
    <>
      <PageTitle actions={<Button onClick={() => setAdding(true)}>Upload video</Button>}>
        Videos
      </PageTitle>
      <ErrorNote error={jobs.error} retry={() => jobs.refetch()} />
      {jobs.isPending && <Loading />}
      {jobs.data?.total === 0 && (
        <Empty title="No videos yet">
          Upload a recording from a traffic camera. The AI looks for violations and sends them to
          the officers for review.
        </Empty>
      )}
      <ul className="space-y-3">
        {jobs.data?.items.map((job) => (
          <JobRow key={job.id} job={job} />
        ))}
      </ul>
      <Pager total={jobs.data?.total ?? 0} offset={offset} size={SIZE} onChange={setOffset} />
      {adding && <Upload onClose={() => setAdding(false)} />}
    </>
  );
}

function JobRow({ job }: { job: Job }) {
  const running = job.status === "PROCESSING";
  const inactive = Object.entries(job.summary?.modules ?? {}).filter(([, s]) => s !== "active");
  return (
    <li className="rounded-md border border-line bg-white p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="font-semibold">
            Video {job.id}, {job.camera.location}
          </p>
          <p className="text-muted">Recorded {formatDateTime(job.recorded_at)}</p>
        </div>
        <Status value={job.status} />
      </div>
      {running && (
        <div className="mt-3 flex items-center gap-3">
          <progress max={100} value={job.progress} className="h-2 flex-1 accent-sign">
            {job.progress}%
          </progress>
          <span className="tabular-nums">{job.progress}%</span>
        </div>
      )}
      {job.error && <p className="mt-3 text-stop">{job.error}</p>}
      {job.summary && (
        <>
          <p className="mt-3">
            {job.summary.violations} {job.summary.violations === 1 ? "violation" : "violations"} found.
            Vehicles seen:{" "}
            {Object.entries(job.summary.vehicles)
              .map(([type, count]) => `${count} ${humanise(type).toLowerCase()}`)
              .join(", ") || "none"}
            . {job.summary.video_seconds} s of video took {job.summary.processing_seconds} s.
          </p>
          {inactive.length > 0 && (
            <details className="mt-2">
              <summary className="min-h-11 cursor-pointer content-center font-medium text-sign">
                {inactive.length} checks did not run
              </summary>
              <ul className="mt-1 space-y-1">
                {inactive.map(([name, reason]) => (
                  <li key={name}>
                    {humanise(name)}: <span className="text-muted">{reason}</span>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}
    </li>
  );
}

function Upload({ onClose }: { onClose: () => void }) {
  const cache = useQueryClient();
  const [problem, setProblem] = useState<string>();
  const cameras = useQuery({
    queryKey: ["cameras"],
    queryFn: () => api.get<Camera[]>("/cameras"),
  });
  const upload = useMutation({
    mutationFn: (form: FormData) => api.post<Job>("/ai/process-video", form),
    onSuccess: () => {
      cache.invalidateQueries({ queryKey: ["jobs"] });
      onClose();
    },
  });
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    if (!(form.get("video") as File).size) {
      setProblem("Choose a video file");
      return;
    }
    const local = form.get("recorded_at") as string;
    if (local) form.set("recorded_at", new Date(local).toISOString());
    else form.delete("recorded_at");
    upload.mutate(form);
  };
  return (
    <Dialog title="Upload a traffic video" onClose={onClose}>
      <form className="space-y-4" onSubmit={submit}>
        <Select label="Camera" name="camera_id" hint="Its calibration is used to measure speed">
          {cameras.data
            ?.filter((c) => c.is_active)
            .map((camera) => (
              <option key={camera.id} value={camera.id}>
                {camera.code}, {camera.location}
              </option>
            ))}
        </Select>
        <Input
          label="Video"
          name="video"
          type="file"
          accept="video/mp4,video/x-msvideo,video/webm,video/x-matroska,.mkv"
          hint="MP4, AVI, MKV or WebM"
          error={problem}
          onChange={() => setProblem(undefined)}
        />
        <Input
          label="Start of the recording"
          name="recorded_at"
          type="datetime-local"
          hint="Used as the time of each violation. Left empty, it is the upload time."
        />
        <ErrorNote error={upload.error ?? cameras.error} />
        <div className="flex gap-3">
          <Button type="submit" busy={upload.isPending}>
            {upload.isPending ? "Uploading…" : "Upload video"}
          </Button>
          <Button kind="plain" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
