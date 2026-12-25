"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import {
  Boxes,
  Layers,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  Upload,
} from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { RequireRole } from "@/components/auth-gate";
import {
  AlertBanner,
  Button,
  Card,
  EmptyState,
  Field,
  Input,
  Modal,
  PageHeader,
  Pagination,
  Skeleton,
} from "@/components/ui";
import { apiFetch, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { loadAllInventory } from "@/lib/loaders";
import type { BOM, BOMImportPreview, Page } from "@/lib/types";
import { useDebouncedValue } from "@/lib/use-debounced";
import { buttonClass, formatDateTime } from "@/lib/utils";

import {
  BomDetailModal,
  BomFormModal,
  ImportPreviewModal,
  useInvalidateBomData,
} from "./bom-modals";

export default function BomsPage() {
  return (
    <RequireRole roles={["ADMIN", "SUPER_ADMIN", "USER"]}>
      <BomsContent />
    </RequireRole>
  );
}

function BomsContent() {
  const { user } = useAuth();
  const invalidate = useInvalidateBomData();
  const isAdmin = user?.role === "ADMIN" || user?.role === "SUPER_ADMIN";
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [detailBomId, setDetailBomId] = useState<string | null>(null);
  const [formBom, setFormBom] = useState<BOM | "new" | null>(null);
  const [deleteBom, setDeleteBom] = useState<BOM | null>(null);
  const [importState, setImportState] = useState<{
    bom: BOM | null;
    preview: BOMImportPreview;
    fileName: string;
  } | null>(null);
  const debouncedSearch = useDebouncedValue(search);

  const bomsQuery = useQuery({
    queryKey: ["boms", { page, q: debouncedSearch }],
    queryFn: () =>
      apiFetch<Page<BOM>>(
        `/boms?page=${page}&page_size=12&q=${encodeURIComponent(debouncedSearch)}&sort=name&order=asc`,
      ),
  });

  const inventoryQuery = useQuery({
    queryKey: ["inventory", "all-options"],
    queryFn: loadAllInventory,
    enabled: isAdmin && formBom !== null,
  });

  const previewImport = useMutation({
    mutationFn: (file: File) => {
      const formData = new FormData();
      formData.append("file", file);
      return apiFetch<BOMImportPreview>("/boms/import/preview", {
        method: "POST",
        body: formData,
      });
    },
    onSuccess: (preview, file) => {
      setImportState({ bom: null, preview, fileName: file.name });
    },
    onError: (error) =>
      toast.error(errorMessage(error, "Unable to read BOM Excel file.")),
  });

  const deleteMutation = useMutation({
    mutationFn: (bomId: string) =>
      apiFetch<{ message: string }>(`/boms/${bomId}`, { method: "DELETE" }),
    onSuccess: () => {
      invalidate();
      setDeleteBom(null);
      toast.success("BOM deleted");
    },
    onError: (error) => toast.error(errorMessage(error, "Unable to delete BOM.")),
  });

  const canImport = isAdmin && !previewImport.isPending;

  return (
    <div className="animate-rise-in">
      <PageHeader
        eyebrow="Reusable templates"
        title="BOM templates"
        description="Create reusable bills of materials, confirm Excel imports before saving, inspect paginated components and revision history, and edit manually or by re-importing an updated Excel file."
        actions={
          isAdmin ? (
            <div className="flex flex-wrap gap-2">
              <label
                className={buttonClass(
                  "outline",
                  "md",
                  canImport ? undefined : "pointer-events-none opacity-50",
                )}
              >
                <Upload className="h-4 w-4" />
                {previewImport.isPending ? "Reading Excel…" : "Import Excel"}
                <input
                  type="file"
                  accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                  className="hidden"
                  disabled={!canImport}
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    event.target.value = "";
                    if (file) previewImport.mutate(file);
                  }}
                />
              </label>
              <Button onClick={() => setFormBom("new")}>
                <Plus className="h-4 w-4" />
                New BOM
              </Button>
            </div>
          ) : undefined
        }
      />

      <Card className="mb-5 p-4">
        <Field label="Search BOM templates" htmlFor="bom-search">
          <div className="relative max-w-md">
            <Search className="pointer-events-none absolute top-3 left-3 h-4 w-4 text-slate-400" />
            <Input
              id="bom-search"
              value={search}
              onChange={(event) => {
                setSearch(event.target.value);
                setPage(1);
              }}
              placeholder="Search by name or description"
              className="pl-9"
            />
          </div>
        </Field>
        {isAdmin ? (
          <p className="mt-3 text-[11px] leading-5 text-slate-500">
            Excel format (.xlsx): the first worksheet is read and its BOM table is located by
            the header row containing <code>QTY/PCB</code>, <code>Part Description</code>,{" "}
            <code>Manufacturer Part number</code>, and optionally <code>Jes Part No.</code>.
            Files are parsed in memory and are not stored. Imported components are shown in a
            confirmation table before saving; missing inventory items are created with zero
            stock. Re-importing an existing BOM replaces its component list and records every
            addition, removal, and quantity change in revision history.
          </p>
        ) : null}
      </Card>

      {bomsQuery.isError ? (
        <AlertBanner
          tone="danger"
          title="Unable to load BOM templates"
          action={
            <Button variant="outline" size="sm" onClick={() => bomsQuery.refetch()}>
              <RefreshCw className="h-3.5 w-3.5" />
              Retry
            </Button>
          }
        >
          {errorMessage(bomsQuery.error)}
        </AlertBanner>
      ) : bomsQuery.isLoading ? (
        <Skeleton className="h-72" />
      ) : !bomsQuery.data?.items.length ? (
        <Card>
          <EmptyState
            icon={<Layers className="h-5 w-5" />}
            title={debouncedSearch ? "No BOM templates match this search" : "No BOM templates yet"}
            description={
              isAdmin
                ? "Create a BOM template manually or import one from an Excel (.xlsx) BOM file."
                : "BOM templates will appear here once an Admin creates them."
            }
            action={
              isAdmin ? (
                <Button size="sm" onClick={() => setFormBom("new")}>
                  <Plus className="h-3.5 w-3.5" />
                  New BOM
                </Button>
              ) : undefined
            }
          />
        </Card>
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] text-left text-sm">
              <thead className="bg-slate-50 text-[10px] tracking-wide text-slate-500 uppercase">
                <tr>
                  <th className="px-5 py-3 font-semibold">BOM template</th>
                  <th className="px-5 py-3 font-semibold">Components</th>
                  <th className="px-5 py-3 font-semibold">Created by</th>
                  <th className="px-5 py-3 font-semibold">Last updated</th>
                  <th className="px-5 py-3 text-right font-semibold">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {bomsQuery.data.items.map((bom) => (
                  <tr
                    key={bom.id}
                    onClick={() => setDetailBomId(bom.id)}
                    className="cursor-pointer transition-colors hover:bg-slate-50"
                  >
                    <td className="px-5 py-3.5">
                      <button
                        type="button"
                        onClick={(event) => {
                          event.stopPropagation();
                          setDetailBomId(bom.id);
                        }}
                        className="group text-left"
                      >
                        <span className="font-semibold text-slate-900 group-hover:text-[#0f5c73]">
                          {bom.name}
                        </span>
                        <span className="mt-0.5 block max-w-md truncate text-xs text-slate-500">
                          {bom.description || "No template description."}
                        </span>
                      </button>
                    </td>
                    <td className="px-5 py-3.5 text-xs text-slate-600">
                      <span className="inline-flex items-center gap-1.5">
                        <Boxes className="h-3.5 w-3.5 text-slate-400" />
                        {bom.components.length} component
                        {bom.components.length === 1 ? "" : "s"}
                      </span>
                    </td>
                    <td className="px-5 py-3.5 text-xs text-slate-600">{bom.creator.name}</td>
                    <td className="px-5 py-3.5 text-xs text-slate-600">
                      {formatDateTime(bom.updated_at)}
                    </td>
                    <td
                      className="px-5 py-3.5 text-right"
                      onClick={(event) => event.stopPropagation()}
                    >
                      {isAdmin ? (
                        <div className="flex justify-end gap-1.5">
                          <Button variant="outline" size="sm" onClick={() => setFormBom(bom)}>
                            <Pencil className="h-3.5 w-3.5" />
                            Edit
                          </Button>
                          <Button
                            variant="ghost"
                            size="icon"
                            onClick={() => setDeleteBom(bom)}
                            title="Delete BOM"
                          >
                            <Trash2 className="h-4 w-4 text-red-500" />
                          </Button>
                        </div>
                      ) : (
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => setDetailBomId(bom.id)}
                        >
                          View
                        </Button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination
            page={bomsQuery.data.page}
            pages={bomsQuery.data.pages}
            total={bomsQuery.data.total}
            onPageChange={setPage}
          />
        </Card>
      )}

      {detailBomId ? (
        <BomDetailModal
          key={detailBomId}
          bomId={detailBomId}
          isAdmin={isAdmin}
          onClose={() => setDetailBomId(null)}
          onEdit={(bom) => {
            setDetailBomId(null);
            setFormBom(bom);
          }}
          onDelete={(bom) => {
            setDetailBomId(null);
            setDeleteBom(bom);
          }}
        />
      ) : null}

      {formBom ? (
        <BomFormModal
          key={formBom === "new" ? "new" : formBom.id}
          bom={formBom === "new" ? null : formBom}
          inventory={inventoryQuery.data ?? []}
          inventoryLoading={inventoryQuery.isLoading}
          onClose={() => setFormBom(null)}
          onPreviewImported={(bom, preview, fileName) => {
            setFormBom(null);
            setImportState({ bom, preview, fileName });
          }}
        />
      ) : null}

      {importState ? (
        <ImportPreviewModal
          key={`${importState.bom?.id ?? "new"}-${importState.fileName}-${importState.preview.components.length}`}
          preview={importState.preview}
          existingBom={importState.bom}
          fileName={importState.fileName}
          onClose={() => setImportState(null)}
          onSaved={(saved) => {
            setImportState(null);
            setDetailBomId(saved.id);
          }}
        />
      ) : null}

      {deleteBom ? (
        <Modal
          open
          onClose={() => {
            if (!deleteMutation.isPending) setDeleteBom(null);
          }}
          title="Delete BOM template"
          description={deleteBom.name}
          size="sm"
          footer={
            <>
              <Button
                variant="outline"
                onClick={() => setDeleteBom(null)}
                disabled={deleteMutation.isPending}
              >
                Cancel
              </Button>
              <Button
                variant="danger"
                onClick={() => deleteMutation.mutate(deleteBom.id)}
                loading={deleteMutation.isPending}
              >
                <Trash2 className="h-3.5 w-3.5" />
                Delete BOM
              </Button>
            </>
          }
        >
          <p className="text-sm leading-6 text-slate-600">
            This permanently removes the template and its component list. Templates already attached
            to projects cannot be deleted.
          </p>
        </Modal>
      ) : null}
    </div>
  );
}
