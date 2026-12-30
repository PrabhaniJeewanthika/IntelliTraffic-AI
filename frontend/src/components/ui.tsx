import {
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
  useEffect,
  useId,
  useRef,
} from "react";
import { ApiError, messageOf } from "../lib/api";
import { humanise } from "../lib/format";

type Kind = "primary" | "plain" | "danger";

const buttonKinds: Record<Kind, string> = {
  primary: "bg-sign text-white hover:bg-sign-deep",
  plain: "border border-line bg-white text-ink hover:border-muted",
  danger: "border border-stop bg-white text-stop hover:bg-stop hover:text-white",
};

export function Button({
  kind = "primary",
  busy = false,
  className = "",
  children,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { kind?: Kind; busy?: boolean }) {
  return (
    <button
      type="button"
      {...rest}
      disabled={rest.disabled || busy}
      aria-busy={busy}
      className={`inline-flex min-h-11 items-center justify-center rounded-md px-4 font-semibold whitespace-nowrap disabled:opacity-55 ${buttonKinds[kind]} ${className}`}
    >
      {children}
    </button>
  );
}

const inputClass =
  "w-full min-h-11 rounded-md border border-muted/60 bg-white px-3 py-2 aria-invalid:border-stop aria-invalid:border-2";

interface FieldProps {
  label: string;
  hint?: string;
  error?: string;
}

function Field({
  label,
  hint,
  error,
  children,
}: FieldProps & {
  children: (props: {
    id: string;
    "aria-invalid": boolean;
    "aria-describedby": string | undefined;
  }) => ReactNode;
}) {
  const id = useId();
  const note = error ?? hint;
  return (
    <div>
      <label htmlFor={id} className="mb-1 block font-medium">
        {label}
      </label>
      {children({
        id,
        "aria-invalid": Boolean(error),
        "aria-describedby": note ? `${id}-note` : undefined,
      })}
      {note && (
        <p id={`${id}-note`} className={`mt-1 text-sm ${error ? "text-stop" : "text-muted"}`}>
          {note}
        </p>
      )}
    </div>
  );
}

export function Input({
  label,
  hint,
  error,
  ...rest
}: FieldProps & InputHTMLAttributes<HTMLInputElement>) {
  return (
    <Field label={label} hint={hint} error={error}>
      {(props) => <input {...rest} {...props} className={inputClass} />}
    </Field>
  );
}

export function Textarea({
  label,
  hint,
  error,
  className = "",
  ...rest
}: FieldProps & TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <Field label={label} hint={hint} error={error}>
      {(props) => <textarea rows={4} {...rest} {...props} className={`${inputClass} ${className}`} />}
    </Field>
  );
}

export function Select({
  label,
  hint,
  error,
  children,
  ...rest
}: FieldProps & SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <Field label={label} hint={hint} error={error}>
      {(props) => (
        <select {...rest} {...props} className={inputClass}>
          {children}
        </select>
      )}
    </Field>
  );
}

const tones: Record<string, string> = {
  good: "bg-go/12 text-go",
  bad: "bg-stop/10 text-stop",
  wait: "bg-plate/30 text-[#5d3d00]",
  calm: "bg-sign/10 text-sign",
};
const toneOf: Record<string, keyof typeof tones> = {
  REGISTERED: "good",
  VERIFIED: "good",
  APPROVED: "good",
  PAID: "good",
  SUCCESSFUL: "good",
  COMPLETED: "good",
  ACCEPTED: "good",
  UNREGISTERED: "bad",
  SUSPICIOUS: "bad",
  REJECTED: "bad",
  FAILED: "bad",
  PENDING: "wait",
  UNKNOWN: "wait",
  ISSUED: "wait",
  DISPUTED: "wait",
  OPEN: "wait",
};
const statusText: Record<string, string> = {
  ISSUED: "Unpaid",
  DISPUTED: "Under appeal",
  UNKNOWN: "Unknown vehicle",
  SUSPICIOUS: "Suspicious plate",
  OPEN: "Waiting for decision",
};

export function Status({ value }: { value: string }) {
  return (
    <span
      className={`inline-block rounded px-2 py-0.5 text-sm font-medium whitespace-nowrap ${tones[toneOf[value] ?? "calm"]}`}
    >
      {statusText[value] ?? humanise(value)}
    </span>
  );
}

/** A registration number drawn like the plate itself: province small, on yellow. */
export function Plate({
  number,
  size = "sm",
}: {
  number: string | null | undefined;
  size?: "sm" | "lg";
}) {
  const large = size === "lg";
  if (!number) {
    return (
      <span
        className={`inline-block rounded border border-dashed border-muted px-2 font-medium text-muted ${large ? "py-3 text-lg" : "py-0.5 text-sm"}`}
      >
        No number read
      </span>
    );
  }
  const match = /^([A-Z]{2}) (.+)$/.exec(number);
  return (
    <span
      className={`inline-flex items-center rounded border-ink bg-plate font-plate leading-none font-semibold whitespace-nowrap text-ink tabular-nums ${large ? "gap-3 border-3 px-4 py-2 text-5xl" : "gap-1.5 border-[1.5px] px-2 py-1 text-xl"}`}
    >
      {match && <span className={large ? "text-xl" : "text-xs"}>{match[1]}</span>}
      {match ? match[2] : number}
    </span>
  );
}

export function PageTitle({ children, actions }: { children: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-3xl font-semibold">{children}</h1>
      {actions}
    </div>
  );
}

export function ErrorNote({ error, retry }: { error: unknown; retry?: () => void }) {
  if (!error) return null;
  // Field errors are already shown next to their fields.
  return (
    <div role="alert" className="rounded-md border-l-4 border-stop bg-white px-4 py-3">
      <p>{messageOf(error)}</p>
      {retry && (
        <button type="button" onClick={retry} className="mt-1 min-h-11 font-semibold text-sign underline">
          Try again
        </button>
      )}
    </div>
  );
}

export function fieldErrors(error: unknown): Record<string, string> {
  return error instanceof ApiError ? error.fields : {};
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-md border border-dashed border-muted/50 px-6 py-10 text-center">
      <p className="text-lg font-semibold">{title}</p>
      {children && <div className="mx-auto mt-1 max-w-prose text-muted">{children}</div>}
    </div>
  );
}

export function Loading({ rows = 4 }: { rows?: number }) {
  return (
    <div role="status" aria-label="Loading" className="space-y-2">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="h-14 animate-pulse rounded-md bg-line/60" />
      ))}
    </div>
  );
}

export function Table({ head, children }: { head: string[]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto rounded-md border border-line bg-white">
      <table className="w-full text-left">
        <thead className="border-b border-line text-sm text-muted">
          <tr>
            {head.map((title) => (
              <th key={title} scope="col" className="px-4 py-3 font-medium whitespace-nowrap">
                {title}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line [&_td]:px-4 [&_td]:py-3">{children}</tbody>
      </table>
    </div>
  );
}

export function Pager({
  total,
  offset,
  size,
  onChange,
}: {
  total: number;
  offset: number;
  size: number;
  onChange: (offset: number) => void;
}) {
  if (total <= size) return null;
  return (
    <nav aria-label="Pages" className="mt-4 flex items-center gap-3">
      <Button kind="plain" disabled={offset === 0} onClick={() => onChange(offset - size)}>
        Previous
      </Button>
      <span className="text-muted tabular-nums">
        {offset + 1} to {Math.min(offset + size, total)} of {total}
      </span>
      <Button kind="plain" disabled={offset + size >= total} onClick={() => onChange(offset + size)}>
        Next
      </Button>
    </nav>
  );
}

export function Dialog({
  title,
  onClose,
  wide = false,
  children,
}: {
  title: string;
  onClose: () => void;
  wide?: boolean;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    // The native dialog traps focus, closes on Escape and gives focus back.
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-labelledby={id}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      className={`m-auto w-[calc(100%-2rem)] rounded-lg bg-white p-6 text-ink backdrop:bg-ink/60 ${wide ? "max-w-3xl" : "max-w-lg"}`}
    >
      <h2 id={id} className="mb-4 text-2xl font-semibold">
        {title}
      </h2>
      {children}
    </dialog>
  );
}

export function Facts({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2">
      {items.map(([label, value]) => (
        <div key={label} className="contents">
          <dt className="text-muted">{label}</dt>
          <dd className="min-w-0 font-medium break-words">{value}</dd>
        </div>
      ))}
    </dl>
  );
}
