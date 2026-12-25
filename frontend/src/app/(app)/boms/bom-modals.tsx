"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  History,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  Upload,
} from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { toast } from "sonner";

import {
  AlertBanner,
  Avatar,
  Badge,
  Button,
  Field,
  Input,
  Modal,
  Pagination,
  SearchableSelect,
  Skeleton,
} from "@/components/ui";
import { apiFetch, errorMessage } from "@/lib/api";
import type {
  BOM,
  BOMHistoryChange,
  BOMHistoryEntry,
  BOMImportPreview,
  BOMImportPreviewComponent,
  InventoryItem,
  Page,
} from "@/lib/types";
import { cn, formatDateTime } from "@/lib/utils";

const COMPONENT_PAGE_SIZE = 20;
const PREVIEW_PAGE_SIZE = 25;
const HISTORY_PAGE_SIZE = 10;

export function useInvalidateBomData() {
  const queryClient = useQueryClient();
  return () => {
    void queryClient.invalidateQueries({ queryKey: ["boms"] });
    void queryClient.invalidateQueries({ queryKey: ["bom"] });
    void queryClient.invalidateQueries({ queryKey: ["bom-history"] });
    void queryClient.invalidateQueries({ queryKey: ["inventory"] });
    void queryClient.invalidateQueries({ queryKey: ["projects"] });
    void queryClient.invalidateQueries({ queryKey: ["project"] });
  };
}

function matchesSearch(values: (string | null | undefined)[], search: string) {
  const term = search.trim().toLowerCase();
  if (!term) return true;
  return values.some((value) => (value ?? "").toLowerCase().includes(term));
}

export function ImportPreviewModal({
  preview,
  existingBom,
  fileName,
  onClose,
  onSaved,
}: {
  preview: BOMImportPreview;
  existingBom: BOM | null;
  fileName: string;
  onClose: () => void;
  onSaved: (bom: BOM) => void;
}) {
  const invalidate = useInvalidateBomData();
  const [name, setName] = useState(preview.name);
  const [description, setDescription] = useState(preview.description ?? "");
  const [rows, setRows] = useState<BOMImportPreviewComponent[]>(preview.components);
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [error, setError] = useState<string | null>(null);

  const filteredRows = useMemo(
    () => rows.filter((row) => matchesSearch([row.sku, row.name], search)),
    [rows, search],
  );
  const pages = Math.max(1, Math.ceil(filteredRows.length / PREVIEW_PAGE_SIZE));
  const currentPage = Math.min(page, pages);
  const visibleRows = filteredRows.slice(
    (currentPage - 1) * PREVIEW_PAGE_SIZE,
    currentPage * PREVIEW_PAGE_SIZE,
  );

  const mutation = useMutation({
    mutationFn: () => {
      const payload = {
        name: name.trim(),
        description: description.trim() || null,
        components: rows.map((row) => ({
          sku: row.sku,
          name: row.name,
          quantity_per_unit: row.quantity_per_unit,
        })),
      };
      return existingBom
        ? apiFetch<BOM>(`/boms/${existingBom.id}/import/confirm`, {
            method: "POST",
            body: JSON.stringify(payload),
          })
        : apiFetch<BOM>("/boms/import/confirm", {
            method: "POST",
            body: JSON.stringify(payload),
          });
    },
    onSuccess: (saved) => {
      invalidate();
      toast.success(
        existingBom
          ? `BOM “${saved.name}” updated from Excel`
          : `Imported BOM “${saved.name}”`,
      );
      onSaved(saved);
    },
    onError: (mutationError) => {
      setError(errorMessage(mutationError, "Unable to save the imported BOM."));
    },
  });

  function submit() {
    setError(null);
    if (name.trim().length < 2) {
      setError("BOM name must be at least 2 characters.");
      return;
    }
    if (rows.length === 0) {
      setError("The BOM must contain at least one component.");
      return;
    }
    if (
      rows.some(
        (row) => !Number.isInteger(row.quantity_per_unit) || row.quantity_per_unit < 1,
      )
    ) {
      setError("Every quantity per unit must be a whole number of at least 1.");
      return;
    }
    mutation.mutate();
  }

  return (
    <Modal
      open
      onClose={() => {
        if (!mutation.isPending) onClose();
      }}
      title={existingBom ? "Confirm BOM update from Excel" : "Confirm BOM import"}
      description={`${fileName} · ${rows.length} component${rows.length === 1 ? "" : "s"} parsed`}
      size="xl"
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={mutation.isPending}>
            Cancel
          </Button>
          <Button onClick={submit} loading={mutation.isPending}>
            {existingBom ? "Replace & save BOM" : "Confirm & save BOM"}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <AlertBanner
          tone={existingBom ? "warning" : "info"}
          title={existingBom ? "Review before replacing components" : "Review before saving"}
        >
          {existingBom
            ? `Saving replaces the current ${existingBom.components.length} component${
                existingBom.components.length === 1 ? "" : "s"
              } with the list below. Added, removed, and changed quantities are recorded in revision history.`
            : "No changes have been saved yet. Missing inventory items are created with zero stock when you confirm."}
        </AlertBanner>

        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="BOM name" htmlFor="bom-import-name" required>
            <Input
              id="bom-import-name"
              value={name}
              onChange={(event) => setName(event.target.value)}
              disabled={mutation.isPending}
            />
          </Field>
          <Field label="Description" htmlFor="bom-import-description">
            <Input
              id="bom-import-description"
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="Optional template notes"
              disabled={mutation.isPending}
            />
          </Field>
        </div>

        <div className="space-y-3">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div>
              <p className="text-xs font-semibold text-slate-700">
                Components ({filteredRows.length} of {rows.length})
              </p>
              <p className="mt-0.5 text-[11px] text-slate-500">
                Quantities can be adjusted before saving.
              </p>
            </div>
            <div className="relative w-full max-w-xs">
              <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-slate-400" />
              <Input
                value={search}
                onChange={(event) => {
                  setSearch(event.target.value);
                  setPage(1);
                }}
                placeholder="Search SKU or component"
                className="h-9 pl-9 text-xs"
                aria-label="Search parsed components"
              />
            </div>
          </div>

          {visibleRows.length === 0 ? (
            <p className="rounded-xl border border-dashed border-slate-300 bg-slate-50 px-4 py-6 text-center text-xs text-slate-500">
              No parsed components match this search.
            </p>
          ) : (
            <div className="overflow-x-auto rounded-xl border border-slate-200">
              <table className="w-full min-w-[700px] text-left text-xs">
                <thead className="bg-slate-50 text-[10px] tracking-wide text-slate-500 uppercase">
                  <tr>
                    <th className="w-14 px-4 py-2.5 font-semibold">#</th>
                    <th className="px-4 py-2.5 font-semibold">SKU</th>
                    <th className="px-4 py-2.5 font-semibold">Component</th>
                    <th className="w-32 px-4 py-2.5 font-semibold">Qty / unit</th>
                    <th className="px-4 py-2.5 font-semibold">Inventory</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {visibleRows.map((row, index) => (
                    <tr key={row.sku} className="bg-white">
                      <td className="px-4 py-2.5 text-slate-400 tabular-nums">
                        {(currentPage - 1) * PREVIEW_PAGE_SIZE + index + 1}
                      </td>
                      <td className="px-4 py-2.5 font-mono text-[11px] text-slate-600">
                        {row.sku}
                      </td>
                      <td className="px-4 py-2.5 font-medium text-slate-800">{row.name}</td>
                      <td className="px-4 py-2.5">
                        <Input
                          type="number"
                          min={1}
                          step={1}
                          value={row.quantity_per_unit}
                          onChange={(event) =>
                            setRows((current) =>
                              current.map((item) =>
                                item.sku === row.sku
                                  ? {
                                      ...item,
                                      quantity_per_unit: Number(event.target.value),
                                    }
                                  : item,
                              ),
                            )
                          }
                          className="h-8 text-right tabular-nums"
                          aria-label={`Quantity per unit for ${row.sku}`}
                          disabled={mutation.isPending}
                        />
                      </td>
                      <td className="px-4 py-2.5">
                        {row.creates_inventory_item ? (
                          <Badge className="border-amber-200 bg-amber-50 text-amber-800">
                            New item · zero stock
                          </Badge>
                        ) : (
                          <Badge className="border-emerald-200 bg-emerald-50 text-emerald-800">
                            In stock · {row.quantity_available ?? 0}
                          </Badge>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {filteredRows.length > PREVIEW_PAGE_SIZE ? (
            <div className="overflow-hidden rounded-xl border border-slate-200">
              <Pagination
                page={currentPage}
                pages={pages}
                total={filteredRows.length}
                onPageChange={setPage}
              />
            </div>
          ) : null}
        </div>

        {error ? (
          <p className="rounded-lg bg-red-50 px-3 py-2 text-xs font-medium text-red-700">
            {error}
          </p>
        ) : null}
      </div>
    </Modal>
  );
}

function HistoryChangeRow({ change }: { change: BOMHistoryChange }) {
  const label = change.item_name
    ? `${change.item_name} (${change.sku})`
    : change.sku;
  if (change.change_type === "ADDED") {
    return (
      <li className="flex items-start gap-1.5 text-emerald-800">
        <Plus className="mt-0.5 h-3.5 w-3.5 shrink-0" />
        <span>
          Added <strong>{label}</strong> · qty/unit {change.quantity_per_unit}
        </span>
      </li>
    );
  }
  if (change.change_type === "REMOVED") {
    return (
      <li className="flex items-start gap-1.5 text-red-700">
        <Trash2 className="mt-0.5 h-3.5 w-3.5 shrink-0" />
        <span>
          Removed <strong>{label}</strong> · was qty/unit {change.previous_quantity}
        </span>
      </li>
    );
  }
  return (
    <li className="flex items-start gap-1.5 text-amber-800">
      <RefreshCw className="mt-0.5 h-3.5 w-3.5 shrink-0" />
      <span>
        Quantity changed for <strong>{label}</strong> · {change.previous_quantity} →{" "}
        {change.quantity_per_unit}
      </span>
    </li>
  );
}

export function BomDetailModal({
  bomId,
  isAdmin,
  onClose,
  onEdit,
  onDelete,
}: {
  bomId: string;
  isAdmin: boolean;
  onClose: () => void;
  onEdit: (bom: BOM) => void;
  onDelete: (bom: BOM) => void;
}) {
  const [componentSearch, setComponentSearch] = useState("");
  const [componentPage, setComponentPage] = useState(1);
  const [historyPage, setHistoryPage] = useState(1);

  const bomQuery = useQuery({
    queryKey: ["bom", bomId],
    queryFn: () => apiFetch<BOM>(`/boms/${bomId}`),
  });
  const historyQuery = useQuery({
    queryKey: ["bom-history", bomId, historyPage],
    queryFn: () =>
      apiFetch<Page<BOMHistoryEntry>>(
        `/boms/${bomId}/history?page=${historyPage}&page_size=${HISTORY_PAGE_SIZE}`,
      ),
  });

  const bom = bomQuery.data;
  const filteredComponents = useMemo(() => {
    const components = bom?.components ?? [];
    return components.filter((component) =>
      matchesSearch([component.item.name, component.item.sku], componentSearch),
    );
  }, [bom, componentSearch]);
  const pages = Math.max(1, Math.ceil(filteredComponents.length / COMPONENT_PAGE_SIZE));
  const currentPage = Math.min(componentPage, pages);
  const visibleComponents = filteredComponents.slice(
    (currentPage - 1) * COMPONENT_PAGE_SIZE,
    currentPage * COMPONENT_PAGE_SIZE,
  );

  return (
    <Modal
      open
      onClose={onClose}
      title={bom ? bom.name : "BOM details"}
      description={
        bom
          ? `${bom.components.length} component${bom.components.length === 1 ? "" : "s"} · Created by ${bom.creator.name} · Updated ${formatDateTime(bom.updated_at)}`
          : "View components and revision history"
      }
      size="xl"
      footer={
        <>
          {bom && isAdmin ? (
            <Button variant="danger" onClick={() => onDelete(bom)}>
              <Trash2 className="h-3.5 w-3.5" />
              Delete BOM
            </Button>
          ) : null}
          {bom && isAdmin ? (
            <Button variant="outline" onClick={() => onEdit(bom)}>
              <Pencil className="h-3.5 w-3.5" />
              Edit BOM
            </Button>
          ) : null}
          <Button variant="outline" onClick={onClose}>
            Close
          </Button>
        </>
      }
    >
      {bomQuery.isError ? (
        <AlertBanner
          tone="danger"
          title="Unable to load BOM template"
          action={
            <Button variant="outline" size="sm" onClick={() => bomQuery.refetch()}>
              <RefreshCw className="h-3.5 w-3.5" />
              Retry
            </Button>
          }
        >
          {errorMessage(bomQuery.error)}
        </AlertBanner>
      ) : bomQuery.isLoading || !bom ? (
        <div className="space-y-3">
          <Skeleton className="h-16" />
          <Skeleton className="h-56" />
          <Skeleton className="h-40" />
        </div>
      ) : (
        <div className="space-y-6">
          {bom.description ? (
            <p className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-xs leading-5 text-slate-600">
              {bom.description}
            </p>
          ) : null}

          <section className="space-y-3">
            <div className="flex flex-wrap items-end justify-between gap-3">
              <div>
                <h3 className="text-xs font-semibold tracking-wide text-slate-700 uppercase">
                  Components ({filteredComponents.length} of {bom.components.length})
                </h3>
                <p className="mt-0.5 text-[11px] text-slate-500">
                  Quantity per finished unit and current inventory stock.
                </p>
              </div>
              {bom.components.length > 0 ? (
                <div className="relative w-full max-w-xs">
                  <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-slate-400" />
                  <Input
                    value={componentSearch}
                    onChange={(event) => {
                      setComponentSearch(event.target.value);
                      setComponentPage(1);
                    }}
                    placeholder="Search component or SKU"
                    className="h-9 pl-9 text-xs"
                    aria-label="Search BOM components"
                  />
                </div>
              ) : null}
            </div>

            {bom.components.length === 0 ? (
              <p className="rounded-xl border border-dashed border-slate-300 bg-slate-50 px-4 py-6 text-center text-xs text-slate-500">
                No components yet. Edit this BOM or re-import an Excel file to add components.
              </p>
            ) : visibleComponents.length === 0 ? (
              <p className="rounded-xl border border-dashed border-slate-300 bg-slate-50 px-4 py-6 text-center text-xs text-slate-500">
                No components match this search.
              </p>
            ) : (
              <div className="overflow-x-auto rounded-xl border border-slate-200">
                <table className="w-full min-w-[620px] text-left text-xs">
                  <thead className="bg-slate-50 text-[10px] tracking-wide text-slate-500 uppercase">
                    <tr>
                      <th className="w-14 px-4 py-2.5 font-semibold">#</th>
                      <th className="px-4 py-2.5 font-semibold">Component</th>
                      <th className="w-32 px-4 py-2.5 text-right font-semibold">
                        Qty / unit
                      </th>
                      <th className="w-32 px-4 py-2.5 text-right font-semibold">In stock</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {visibleComponents.map((component, index) => (
                      <tr key={component.id} className="bg-white">
                        <td className="px-4 py-2.5 text-slate-400 tabular-nums">
                          {(currentPage - 1) * COMPONENT_PAGE_SIZE + index + 1}
                        </td>
                        <td className="px-4 py-2.5">
                          <p className="font-medium text-slate-900">{component.item.name}</p>
                          <p className="mt-0.5 font-mono text-[10px] text-slate-500">
                            {component.item.sku}
                          </p>
                        </td>
                        <td className="px-4 py-2.5 text-right font-semibold text-slate-800 tabular-nums">
                          {component.quantity_per_unit}
                        </td>
                        <td className="px-4 py-2.5 text-right text-slate-600 tabular-nums">
                          {component.item.quantity_available}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {filteredComponents.length > COMPONENT_PAGE_SIZE ? (
              <div className="overflow-hidden rounded-xl border border-slate-200">
                <Pagination
                  page={currentPage}
                  pages={pages}
                  total={filteredComponents.length}
                  onPageChange={setComponentPage}
                />
              </div>
            ) : null}
          </section>

          <section className="space-y-3 border-t border-slate-100 pt-5">
            <div className="flex items-start gap-2">
              <History className="mt-0.5 h-4 w-4 text-slate-400" />
              <div>
                <h3 className="text-xs font-semibold tracking-wide text-slate-700 uppercase">
                  Revision history
                  {historyQuery.data ? ` (${historyQuery.data.total})` : ""}
                </h3>
                <p className="mt-0.5 text-[11px] text-slate-500">
                  Component additions, removals, and quantity changes, newest first.
                </p>
              </div>
            </div>

            {historyQuery.isError ? (
              <AlertBanner
                tone="danger"
                title="Unable to load revision history"
                action={
                  <Button variant="outline" size="sm" onClick={() => historyQuery.refetch()}>
                    <RefreshCw className="h-3.5 w-3.5" />
                    Retry
                  </Button>
                }
              >
                {errorMessage(historyQuery.error)}
              </AlertBanner>
            ) : historyQuery.isLoading ? (
              <div className="space-y-2">
                <Skeleton className="h-20" />
                <Skeleton className="h-20" />
              </div>
            ) : !historyQuery.data?.items.length ? (
              <p className="rounded-xl border border-dashed border-slate-300 bg-slate-50 px-4 py-6 text-center text-xs text-slate-500">
                No revision history recorded yet.
              </p>
            ) : (
              <>
                <ol className="space-y-2.5">
                  {historyQuery.data.items.map((entry) => (
                    <li
                      key={entry.id}
                      className="rounded-xl border border-slate-200 bg-slate-50/50 p-3.5"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <Avatar
                            name={entry.actor?.name ?? "System"}
                            className="h-7 w-7 text-[10px]"
                          />
                          <div>
                            <p className="text-xs font-semibold text-slate-800">
                              {entry.actor?.name ?? "System"}
                            </p>
                            <p className="text-[11px] text-slate-500">
                              {formatDateTime(entry.created_at)}
                            </p>
                          </div>
                        </div>
                        <Badge className="border-slate-200 bg-white text-slate-600">
                          {entry.action.replaceAll("_", " ")}
                        </Badge>
                      </div>
                      <p className="mt-2 text-xs font-medium text-slate-700">
                        {entry.summary}
                      </p>
                      {entry.changes.length > 0 ? (
                        <ul className="mt-2 space-y-1 text-[11px]">
                          {entry.changes.map((change, index) => (
                            <HistoryChangeRow
                              key={`${change.change_type}-${change.sku}-${index}`}
                              change={change}
                            />
                          ))}
                        </ul>
                      ) : null}
                    </li>
                  ))}
                </ol>
                {historyQuery.data.pages > 1 ? (
                  <div className="overflow-hidden rounded-xl border border-slate-200">
                    <Pagination
                      page={historyQuery.data.page}
                      pages={historyQuery.data.pages}
                      total={historyQuery.data.total}
                      onPageChange={setHistoryPage}
                    />
                  </div>
                ) : null}
              </>
            )}
          </section>
        </div>
      )}
    </Modal>
  );
}

type EditableRow = { item_id: string; quantity_per_unit: number };

export function BomFormModal({
  bom,
  inventory,
  inventoryLoading,
  onClose,
  onPreviewImported,
}: {
  bom: BOM | null;
  inventory: InventoryItem[];
  inventoryLoading: boolean;
  onClose: () => void;
  onPreviewImported: (bom: BOM, preview: BOMImportPreview, fileName: string) => void;
}) {
  const invalidate = useInvalidateBomData();
  const [activeTab, setActiveTab] = useState<"manual" | "reimport">("manual");
  const [name, setName] = useState(bom?.name ?? "");
  const [description, setDescription] = useState(bom?.description ?? "");
  const [rows, setRows] = useState<EditableRow[]>(
    bom?.components.map((component) => ({
      item_id: component.item.id,
      quantity_per_unit: component.quantity_per_unit,
    })) ?? [],
  );
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [newItemId, setNewItemId] = useState("");
  const [newQuantity, setNewQuantity] = useState(1);
  const [error, setError] = useState<string | null>(null);
  const firstInputRef = useRef<HTMLInputElement>(null);

  const itemDetails = useMemo(() => {
    const map = new Map<
      string,
      { name: string; sku: string; quantity_available: number }
    >();
    bom?.components.forEach((component) => {
      map.set(component.item.id, {
        name: component.item.name,
        sku: component.item.sku,
        quantity_available: component.item.quantity_available,
      });
    });
    inventory.forEach((item) => {
      map.set(item.id, {
        name: item.name,
        sku: item.sku,
        quantity_available: item.quantity_available,
      });
    });
    return map;
  }, [bom, inventory]);

  const filteredRows = useMemo(
    () =>
      rows
        .map((row, index) => ({ row, index, details: itemDetails.get(row.item_id) }))
        .filter(({ row, details }) =>
          matchesSearch([details?.name, details?.sku, row.item_id], search),
        ),
    [rows, itemDetails, search],
  );
  const pages = Math.max(1, Math.ceil(filteredRows.length / COMPONENT_PAGE_SIZE));
  const currentPage = Math.min(page, pages);
  const visibleRows = filteredRows.slice(
    (currentPage - 1) * COMPONENT_PAGE_SIZE,
    currentPage * COMPONENT_PAGE_SIZE,
  );
  const selectableInventory = inventory.filter(
    (item) => !rows.some((row) => row.item_id === item.id),
  );

  const mutation = useMutation({
    mutationFn: () => {
      const payload = {
        name: name.trim(),
        description: description.trim() || null,
        components: rows.map((row) => ({
          item_id: row.item_id,
          quantity_per_unit: row.quantity_per_unit,
        })),
      };
      return bom
        ? apiFetch<BOM>(`/boms/${bom.id}`, {
            method: "PATCH",
            body: JSON.stringify(payload),
          })
        : apiFetch<BOM>("/boms", {
            method: "POST",
            body: JSON.stringify(payload),
          });
    },
    onSuccess: () => {
      invalidate();
      toast.success(bom ? "BOM template updated" : "BOM template created");
      onClose();
    },
    onError: (mutationError) => {
      setError(errorMessage(mutationError, "Unable to save BOM template."));
    },
  });

  const previewMutation = useMutation({
    mutationFn: (file: File) => {
      if (!bom) throw new Error("Select an existing BOM first.");
      const formData = new FormData();
      formData.append("file", file);
      return apiFetch<BOMImportPreview>(`/boms/${bom.id}/import/preview`, {
        method: "POST",
        body: formData,
      });
    },
    onSuccess: (preview, file) => {
      if (!bom) return;
      onPreviewImported(bom, preview, file.name);
    },
    onError: (mutationError) => {
      setError(errorMessage(mutationError, "Unable to read BOM Excel file."));
    },
  });

  function submit() {
    setError(null);
    if (name.trim().length < 2) {
      setError("BOM name must be at least 2 characters.");
      return;
    }
    if (rows.some((row) => !row.item_id)) {
      setError("Select an inventory item for every component row.");
      return;
    }
    if (
      rows.some(
        (row) => !Number.isInteger(row.quantity_per_unit) || row.quantity_per_unit < 1,
      )
    ) {
      setError("Every quantity per unit must be a whole number of at least 1.");
      return;
    }
    mutation.mutate();
  }

  function addRow() {
    setError(null);
    if (!newItemId) {
      setError("Select an inventory item to add.");
      return;
    }
    if (!Number.isInteger(newQuantity) || newQuantity < 1) {
      setError("Quantity per unit must be a whole number of at least 1.");
      return;
    }
    setRows((current) => [...current, { item_id: newItemId, quantity_per_unit: newQuantity }]);
    setNewItemId("");
    setNewQuantity(1);
  }

  function removeRow(index: number) {
    setRows((current) => current.filter((_, itemIndex) => itemIndex !== index));
  }

  function updateQuantity(index: number, value: number) {
    setRows((current) =>
      current.map((row, itemIndex) =>
        itemIndex === index ? { ...row, quantity_per_unit: value } : row,
      ),
    );
  }

  const busy = mutation.isPending || previewMutation.isPending;

  return (
    <Modal
      open
      onClose={() => {
        if (!busy) onClose();
      }}
      title={bom ? "Edit BOM template" : "New BOM template"}
      description={
        bom
          ? "Edit components manually or re-import an updated Excel BOM."
          : "Define the quantity of each component needed per finished unit."
      }
      size="xl"
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          {activeTab === "manual" ? (
            <Button onClick={submit} loading={mutation.isPending} disabled={busy}>
              {bom ? "Save BOM" : "Create BOM"}
            </Button>
          ) : null}
        </>
      }
    >
      <div className="space-y-4">
        {bom ? (
          <div className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-1">
            <button
              type="button"
              onClick={() => {
                setActiveTab("manual");
                setError(null);
              }}
              className={cn(
                "rounded-md px-3 py-1.5 text-xs font-semibold transition",
                activeTab === "manual"
                  ? "bg-white text-slate-900 shadow-sm"
                  : "text-slate-500 hover:text-slate-800",
              )}
            >
              Manual edit
            </button>
            <button
              type="button"
              onClick={() => {
                setActiveTab("reimport");
                setError(null);
              }}
              className={cn(
                "rounded-md px-3 py-1.5 text-xs font-semibold transition",
                activeTab === "reimport"
                  ? "bg-white text-slate-900 shadow-sm"
                  : "text-slate-500 hover:text-slate-800",
              )}
            >
              Re-import Excel
            </button>
          </div>
        ) : null}

        {activeTab === "reimport" && bom ? (
          <div className="space-y-4">
            <AlertBanner tone="info" title="Replace components from an updated Excel BOM">
              Choose an updated .xlsx file. You will review every parsed component and
              quantity in a confirmation table before anything is saved. The file is read
              in memory and is not stored.
            </AlertBanner>
            <label
              className={cn(
                "flex cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-slate-300 bg-slate-50 px-6 py-10 text-center transition hover:border-[#0f5c73]/50 hover:bg-white",
                previewMutation.isPending && "pointer-events-none opacity-60",
              )}
            >
              <Upload className="h-6 w-6 text-slate-400" />
              <span className="text-xs font-semibold text-slate-700">
                {previewMutation.isPending
                  ? "Reading Excel BOM…"
                  : "Choose updated Excel BOM (.xlsx)"}
              </span>
              <span className="text-[11px] text-slate-500">
                Parsed in memory; missing inventory items will be listed before saving.
              </span>
              <input
                type="file"
                accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                className="hidden"
                disabled={busy}
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  event.target.value = "";
                  if (file) previewMutation.mutate(file);
                }}
              />
            </label>
          </div>
        ) : (
          <>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="BOM name" htmlFor="bom-form-name" required>
                <Input
                  ref={firstInputRef}
                  id="bom-form-name"
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  placeholder="e.g. Control Unit Rev B"
                  disabled={busy}
                />
              </Field>
              <Field label="Description" htmlFor="bom-form-description">
                <Input
                  id="bom-form-description"
                  value={description}
                  onChange={(event) => setDescription(event.target.value)}
                  placeholder="Optional template notes"
                  disabled={busy}
                />
              </Field>
            </div>

            <div className="space-y-3">
              <div className="flex flex-wrap items-end justify-between gap-3">
                <div>
                  <p className="text-xs font-semibold text-slate-700">
                    Components ({filteredRows.length} of {rows.length})
                  </p>
                  <p className="mt-0.5 text-[11px] text-slate-500">
                    Quantities are per finished unit.
                  </p>
                </div>
                {rows.length > 0 ? (
                  <div className="relative w-full max-w-xs">
                    <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-slate-400" />
                    <Input
                      value={search}
                      onChange={(event) => {
                        setSearch(event.target.value);
                        setPage(1);
                      }}
                      placeholder="Search component or SKU"
                      className="h-9 pl-9 text-xs"
                      aria-label="Search BOM components"
                    />
                  </div>
                ) : null}
              </div>

              <div className="grid gap-2 rounded-xl border border-slate-200 bg-slate-50/60 p-3 sm:grid-cols-[1fr_120px_auto]">
                <Field label="Add inventory item" htmlFor="bom-add-item">
                  <SearchableSelect
                    id="bom-add-item"
                    value={newItemId}
                    onChange={setNewItemId}
                    disabled={busy || inventoryLoading}
                    placeholder={
                      inventoryLoading ? "Loading inventory…" : "Select an item"
                    }
                    searchPlaceholder="Search by item name or SKU"
                    emptyMessage="No inventory items match your search"
                    options={selectableInventory.map((item) => ({
                      value: item.id,
                      label: `${item.sku} · ${item.name}`,
                    }))}
                  />
                </Field>
                <Field label="Qty / unit" htmlFor="bom-add-qty">
                  <Input
                    id="bom-add-qty"
                    type="number"
                    min={1}
                    step={1}
                    value={newQuantity}
                    onChange={(event) => setNewQuantity(Number(event.target.value))}
                    disabled={busy}
                  />
                </Field>
                <div className="flex items-end">
                  <Button
                    variant="outline"
                    onClick={addRow}
                    disabled={busy || inventoryLoading || !newItemId}
                  >
                    <Plus className="h-3.5 w-3.5" />
                    Add component
                  </Button>
                </div>
              </div>

              {rows.length === 0 ? (
                <p className="rounded-xl border border-dashed border-slate-300 bg-slate-50 px-4 py-6 text-center text-xs text-slate-500">
                  No components yet. Add at least one component to make this template usable.
                </p>
              ) : visibleRows.length === 0 ? (
                <p className="rounded-xl border border-dashed border-slate-300 bg-slate-50 px-4 py-6 text-center text-xs text-slate-500">
                  No components match this search.
                </p>
              ) : (
                <div className="overflow-x-auto rounded-xl border border-slate-200">
                  <table className="w-full min-w-[640px] text-left text-xs">
                    <thead className="bg-slate-50 text-[10px] tracking-wide text-slate-500 uppercase">
                      <tr>
                        <th className="w-14 px-4 py-2.5 font-semibold">#</th>
                        <th className="px-4 py-2.5 font-semibold">Component</th>
                        <th className="w-32 px-4 py-2.5 font-semibold">Qty / unit</th>
                        <th className="w-28 px-4 py-2.5 text-right font-semibold">
                          In stock
                        </th>
                        <th className="w-14 px-4 py-2.5 font-semibold" />
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {visibleRows.map(({ row, index, details }, visibleIndex) => (
                        <tr key={row.item_id} className="bg-white">
                          <td className="px-4 py-2.5 text-slate-400 tabular-nums">
                            {(currentPage - 1) * COMPONENT_PAGE_SIZE + visibleIndex + 1}
                          </td>
                          <td className="px-4 py-2.5">
                            <p className="font-medium text-slate-900">
                              {details?.name ?? "Unknown inventory item"}
                            </p>
                            <p className="mt-0.5 font-mono text-[10px] text-slate-500">
                              {details?.sku ?? row.item_id}
                            </p>
                          </td>
                          <td className="px-4 py-2.5">
                            <Input
                              type="number"
                              min={1}
                              step={1}
                              value={row.quantity_per_unit}
                              onChange={(event) =>
                                updateQuantity(index, Number(event.target.value))
                              }
                              className="h-8 text-right tabular-nums"
                              aria-label={`Quantity per unit for ${
                                details?.sku ?? row.item_id
                              }`}
                              disabled={busy}
                            />
                          </td>
                          <td className="px-4 py-2.5 text-right text-slate-600 tabular-nums">
                            {details?.quantity_available ?? "—"}
                          </td>
                          <td className="px-4 py-2.5 text-right">
                            <Button
                              variant="ghost"
                              size="icon"
                              onClick={() => removeRow(index)}
                              title="Remove component"
                              disabled={busy}
                            >
                              <Trash2 className="h-4 w-4 text-red-500" />
                            </Button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {filteredRows.length > COMPONENT_PAGE_SIZE ? (
                <div className="overflow-hidden rounded-xl border border-slate-200">
                  <Pagination
                    page={currentPage}
                    pages={pages}
                    total={filteredRows.length}
                    onPageChange={setPage}
                  />
                </div>
              ) : null}
            </div>
          </>
        )}

        {error ? (
          <p className="rounded-lg bg-red-50 px-3 py-2 text-xs font-medium text-red-700">
            {error}
          </p>
        ) : null}
      </div>
    </Modal>
  );
}
