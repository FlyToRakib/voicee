import clsx, { type ClassValue } from "clsx";
import { Check, ChevronDown, Loader2, X } from "lucide-react";
import { AlertDialog, Dialog as D, Select as Sel, Slider as Sl, Tooltip } from "radix-ui";
import type { ComponentProps, ReactNode } from "react";
import { twMerge } from "tailwind-merge";

export const cn = (...classes: ClassValue[]) => twMerge(clsx(classes));

const variants = {
  primary: "bg-accent text-on-accent hover:bg-accent-strong font-semibold",
  outline: "border border-line bg-raised hover:bg-panel",
  ghost: "text-soft hover:bg-panel hover:text-ink",
  danger: "bg-bad text-page font-semibold hover:opacity-90",
};

export function Button({
  variant = "outline",
  busy,
  className,
  children,
  ...props
}: ComponentProps<"button"> & { variant?: keyof typeof variants; busy?: boolean }) {
  return (
    <button
      type="button"
      {...props}
      disabled={props.disabled || busy}
      className={cn(
        "inline-flex h-10 shrink-0 items-center justify-center gap-2 rounded-lg px-4 whitespace-nowrap transition-colors disabled:opacity-50",
        variants[variant],
        className,
      )}
    >
      {busy && <Loader2 className="size-4 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

/** An icon needs a name, which doubles as its tooltip. */
export function IconButton({
  label,
  className,
  children,
  ...props
}: ComponentProps<"button"> & { label: string }) {
  return (
    <Tooltip.Root>
      <Tooltip.Trigger asChild>
        <button
          type="button"
          aria-label={label}
          {...props}
          className={cn(
            "text-soft hover:bg-panel hover:text-ink grid size-10 shrink-0 place-items-center rounded-lg transition-colors disabled:opacity-50 [&_svg]:size-[18px]",
            className,
          )}
        >
          {children}
        </button>
      </Tooltip.Trigger>
      <Tooltip.Portal>
        <Tooltip.Content
          sideOffset={6}
          className="bg-ink text-page z-50 rounded-md px-2 py-1 text-[13px]"
        >
          {label}
        </Tooltip.Content>
      </Tooltip.Portal>
    </Tooltip.Root>
  );
}

const field =
  "border-line bg-raised focus:border-accent w-full rounded-lg border px-3 outline-none focus:ring-2 focus:ring-accent/25";
export const Input = ({ className, ...props }: ComponentProps<"input">) => (
  <input {...props} className={cn(field, "h-10", className)} />
);
export const Textarea = ({ className, ...props }: ComponentProps<"textarea">) => (
  <textarea {...props} className={cn(field, "resize-y py-2.5", className)} />
);

export function Select<T extends string>({
  value,
  onChange,
  options,
  label,
  className,
  disabled,
}: {
  value: T;
  onChange: (value: T) => void;
  options: { value: T; label: string }[];
  label: string;
  className?: string;
  disabled?: boolean;
}) {
  return (
    <Sel.Root value={value} onValueChange={(v) => onChange(v as T)} disabled={disabled}>
      <Sel.Trigger
        aria-label={label}
        className={cn(
          field,
          "flex h-10 items-center justify-between gap-2 text-left disabled:opacity-50",
          className,
        )}
      >
        <span className="truncate">
          <Sel.Value />
        </span>
        <ChevronDown className="text-soft size-4 shrink-0" aria-hidden />
      </Sel.Trigger>
      <Sel.Portal>
        <Sel.Content
          position="popper"
          sideOffset={4}
          className="border-line bg-raised z-50 max-h-(--radix-select-content-available-height) min-w-(--radix-select-trigger-width) overflow-hidden rounded-lg border shadow-lg"
        >
          <Sel.Viewport className="p-1">
            {options.map((option) => (
              <Sel.Item
                key={option.value}
                value={option.value}
                className="data-[highlighted]:bg-panel flex h-9 cursor-pointer items-center justify-between gap-4 rounded-md px-2.5 outline-none"
              >
                <Sel.ItemText>{option.label}</Sel.ItemText>
                <Sel.ItemIndicator>
                  <Check className="text-accent size-4" />
                </Sel.ItemIndicator>
              </Sel.Item>
            ))}
          </Sel.Viewport>
        </Sel.Content>
      </Sel.Portal>
    </Sel.Root>
  );
}

export const Slider = ({
  value,
  onChange,
  label,
  valueText,
  ...props
}: {
  value: number;
  onChange: (value: number) => void;
  min: number;
  max: number;
  step: number;
  label: string;
  valueText?: string;
}) => (
  <Sl.Root
    {...props}
    value={[value]}
    onValueChange={([v]) => onChange(v!)}
    className="relative flex h-6 w-full touch-none items-center select-none"
  >
    <Sl.Track className="bg-line relative h-1.5 grow rounded-full">
      <Sl.Range className="bg-accent absolute h-full rounded-full" />
    </Sl.Track>
    <Sl.Thumb
      aria-label={label}
      aria-valuetext={valueText}
      className="border-accent bg-raised block size-5 rounded-full border-2 shadow-sm"
    />
  </Sl.Root>
);

export function Segmented<T extends string>({
  value,
  onChange,
  options,
  label,
  className,
}: {
  value: T;
  onChange: (value: T) => void;
  options: { value: T; label: string }[];
  label: string;
  className?: string;
}) {
  return (
    <div
      role="radiogroup"
      aria-label={label}
      className={cn("bg-panel border-line inline-flex rounded-lg border p-0.5", className)}
    >
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          role="radio"
          aria-checked={option.value === value}
          onClick={() => onChange(option.value)}
          className={cn(
            "h-8.5 grow rounded-md px-3 whitespace-nowrap transition-colors",
            option.value === value ? "bg-raised text-ink font-medium shadow-sm" : "text-soft hover:text-ink",
          )}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

const overlay = "fixed inset-0 z-40 bg-black/45";
const box =
  "border-line bg-page fixed top-1/2 left-1/2 z-40 flex max-h-[88dvh] w-[calc(100vw-2rem)] -translate-x-1/2 -translate-y-1/2 flex-col rounded-2xl border shadow-2xl outline-none";

export function Dialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  className,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <D.Root open={open} onOpenChange={onOpenChange}>
      <D.Portal>
        <D.Overlay className={overlay} />
        <D.Content className={cn(box, "max-w-lg", className)} {...(!description && { "aria-describedby": undefined })}>
          <div className="flex items-start justify-between gap-4 p-5 pb-3">
            <div>
              <D.Title className="text-lg font-semibold">{title}</D.Title>
              {description && <D.Description className="text-soft mt-1">{description}</D.Description>}
            </div>
            <D.Close asChild>
              <button type="button" aria-label="Close" className="text-soft hover:bg-panel -mt-1 -mr-1 grid size-9 place-items-center rounded-lg">
                <X className="size-5" />
              </button>
            </D.Close>
          </div>
          <div className="min-h-0 overflow-y-auto px-5 pb-5">{children}</div>
        </D.Content>
      </D.Portal>
    </D.Root>
  );
}

export function Confirm({
  open,
  onOpenChange,
  title,
  description,
  action,
  onConfirm,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description: string;
  action: string;
  onConfirm: () => void;
}) {
  return (
    <AlertDialog.Root open={open} onOpenChange={onOpenChange}>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className={overlay} />
        <AlertDialog.Content className={cn(box, "max-w-md p-5")}>
          <AlertDialog.Title className="text-lg font-semibold">{title}</AlertDialog.Title>
          <AlertDialog.Description className="text-soft mt-2">{description}</AlertDialog.Description>
          <div className="mt-5 flex justify-end gap-2">
            <AlertDialog.Cancel asChild>
              <Button>Cancel</Button>
            </AlertDialog.Cancel>
            <AlertDialog.Action asChild>
              <Button variant="danger" onClick={onConfirm}>
                {action}
              </Button>
            </AlertDialog.Action>
          </div>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}

export const Page = ({
  title,
  intro,
  action,
  children,
}: {
  title: string;
  intro?: string;
  action?: ReactNode;
  children: ReactNode;
}) => (
  <div className="mx-auto w-full max-w-5xl px-4 py-6 sm:px-8 sm:py-8">
    <header className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1>{title}</h1>
        {intro && <p className="text-soft mt-1 max-w-[65ch]">{intro}</p>}
      </div>
      {action}
    </header>
    {children}
  </div>
);

export const Empty = ({
  title,
  children,
  action,
}: {
  title: string;
  children: ReactNode;
  action?: ReactNode;
}) => (
  <div className="border-line rounded-xl border border-dashed px-6 py-14 text-center">
    <h2>{title}</h2>
    <p className="text-soft mx-auto mt-1 mb-4 max-w-[46ch]">{children}</p>
    {action}
  </div>
);

export const Section = ({
  title,
  hint,
  children,
}: {
  title: string;
  hint?: ReactNode;
  children: ReactNode;
}) => (
  <section className="border-line grid gap-x-10 gap-y-3 border-t py-6 md:grid-cols-[15rem_minmax(0,1fr)]">
    <div>
      <h2>{title}</h2>
      {hint && <p className="text-soft mt-1 text-sm">{hint}</p>}
    </div>
    <div className="min-w-0">{children}</div>
  </section>
);

export const Notice = ({
  tone = "info",
  children,
}: {
  tone?: "info" | "warn" | "bad";
  children: ReactNode;
}) => (
  <div
    role={tone === "bad" ? "alert" : "status"}
    className={cn(
      "rounded-lg px-4 py-2.5",
      { info: "bg-accent-tint", warn: "bg-warn-tint text-warn", bad: "bg-bad-tint text-bad" }[tone],
    )}
  >
    {children}
  </div>
);

export const Progress = ({ value, label }: { value: number; label: string }) => (
  <div
    role="progressbar"
    aria-label={label}
    aria-valuenow={Math.round(value * 100)}
    aria-valuemin={0}
    aria-valuemax={100}
    className="bg-line h-1.5 w-full overflow-hidden rounded-full"
  >
    <div
      className="bg-accent h-full rounded-full transition-[width] duration-300"
      style={{ width: `${value * 100}%` }}
    />
  </div>
);
