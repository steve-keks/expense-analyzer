import { Command } from "cmdk";
import { Check, ChevronDown, CircleSlash } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { useCategoryOptions } from "@/api/hooks";
import type { CategoryOption } from "@/api/types";
import { cn } from "@/lib/utils";
import { ColorDot, Popover, PopoverContent, PopoverTrigger } from "./ui/primitives";

/** Keyboard-first category search: type to filter, arrows to move, Enter to pick. */
export function CategoryCommand({
  value,
  onSelect,
  allowNone = true,
  autoFocus = true,
  initialSearch = "",
}: {
  value: number | null;
  onSelect: (id: number | null, option?: CategoryOption) => void;
  allowNone?: boolean;
  autoFocus?: boolean;
  initialSearch?: string;
}) {
  const { data: options = [] } = useCategoryOptions();
  const [search, setSearch] = useState(initialSearch);
  const groups = useMemo(() => {
    const tops = options.filter((o) => o.id === o.top_id);
    return tops.map((top) => ({
      top,
      children: options.filter((o) => o.top_id === top.id && o.id !== top.id),
    }));
  }, [options]);
  return (
    <Command
      className="flex w-full flex-col"
      filter={(itemValue, search) =>
        itemValue.toLowerCase().includes(search.toLowerCase()) ? 1 : 0
      }
    >
      <Command.Input
        autoFocus={autoFocus}
        value={search}
        onValueChange={setSearch}
        placeholder="Search categories…"
        className="bg-muted placeholder:text-muted-foreground mb-1 h-9 w-full rounded-lg border-0 px-3 text-sm outline-none"
      />
      <Command.List className="max-h-72 scrollbar-thin overflow-y-auto py-1">
        <Command.Empty className="text-muted-foreground px-3 py-6 text-center text-sm">
          No category found
        </Command.Empty>
        {allowNone && (
          <Command.Item
            value="uncategorized none"
            onSelect={() => onSelect(null)}
            className="text-muted-foreground data-[selected=true]:bg-muted flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-sm"
          >
            <CircleSlash className="size-3.5" /> Uncategorized
          </Command.Item>
        )}
        {groups.map(({ top, children }) => (
          <Command.Group
            key={top.id}
            heading={top.name}
            className="[&_[cmdk-group-heading]]:text-muted-foreground [&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:pt-2 [&_[cmdk-group-heading]]:pb-1 [&_[cmdk-group-heading]]:text-[11px] [&_[cmdk-group-heading]]:font-semibold [&_[cmdk-group-heading]]:tracking-wide [&_[cmdk-group-heading]]:uppercase"
          >
            {[top, ...children].map((o) => (
              <Command.Item
                key={o.id}
                value={`${o.path} ${o.id}`}
                onSelect={() => onSelect(o.id, o)}
                className="data-[selected=true]:bg-muted flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-sm"
              >
                <ColorDot color={o.color} />
                <span className={cn("flex-1 truncate", o.id === top.id && "font-medium")}>
                  {o.id === top.id ? `${o.name} (general)` : o.name}
                </span>
                {value === o.id && <Check className="text-primary size-3.5" />}
              </Command.Item>
            ))}
          </Command.Group>
        ))}
      </Command.List>
    </Command>
  );
}

export function CategoryPicker({
  value,
  onChange,
  className,
  placeholder = "Uncategorized",
  trigger,
  allowNone = true,
}: {
  value: number | null;
  onChange: (id: number | null, option?: CategoryOption) => void;
  className?: string;
  placeholder?: string;
  trigger?: ReactNode;
  allowNone?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const { data: options = [] } = useCategoryOptions();
  const current = options.find((o) => o.id === value);
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        {trigger ?? (
          <button
            type="button"
            className={cn(
              "group hover:border-border hover:bg-card focus-visible:border-ring inline-flex h-8 max-w-full min-w-0 items-center gap-2 rounded-lg border border-transparent px-2 text-left text-[13px] transition-colors focus-visible:outline-none",
              !current && "text-muted-foreground",
              className,
            )}
          >
            <ColorDot color={current?.color} className={cn(!current && "opacity-30")} />
            <span className="truncate">{current ? current.path : placeholder}</span>
            <ChevronDown className="ml-auto size-3.5 shrink-0 opacity-0 transition-opacity group-hover:opacity-60" />
          </button>
        )}
      </PopoverTrigger>
      <PopoverContent className="w-72 p-1.5">
        <CategoryCommand
          value={value}
          allowNone={allowNone}
          onSelect={(id, option) => {
            setOpen(false);
            onChange(id, option);
          }}
        />
      </PopoverContent>
    </Popover>
  );
}

export function CategoryLabel({ id }: { id: number | null }) {
  const { data: options = [] } = useCategoryOptions();
  const o = options.find((x) => x.id === id);
  return (
    <span className="inline-flex min-w-0 items-center gap-2">
      <ColorDot color={o?.color} className={cn(!o && "opacity-30")} />
      <span className={cn("truncate", !o && "text-muted-foreground")}>
        {o ? o.path : "Uncategorized"}
      </span>
    </span>
  );
}
