"use client";

import {
  keepPreviousData,
  useQuery,
} from "@tanstack/react-query";
import {
  ArrowRight,
  ChevronRight,
  RefreshCw,
  ShoppingCart,
} from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { PurchaseStatusBadge } from "@/components/badges";
import {
  requestLines,
  requestSummary,
  requestTotalQuantity,
} from "@/components/purchase-requests";
import {
  AlertBanner,
  Button,
  Card,
  EmptyState,
  Field,
  PageHeader,
  Pagination,
  Select,
  Skeleton,
} from "@/components/ui";
import { apiFetch, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Page, PurchaseRequest, PurchaseRequestStatus } from "@/lib/types";
import {
  buildQuery,
  buttonClass,
  formatDateTime,
  PURCHASE_STATUS_LABELS,
} from "@/lib/utils";

const STATUSES = Object.keys(PURCHASE_STATUS_LABELS) as PurchaseRequestStatus[];

export function PurchasesView() {
  const { user } = useAuth();
  const searchParams = useSearchParams();
  const router = useRouter();
  const initialStatus = searchParams.get("status");
  const [status, setStatus] = useState<PurchaseRequestStatus | "">(
    initialStatus && STATUSES.includes(initialStatus as PurchaseRequestStatus)
      ? (initialStatus as PurchaseRequestStatus)
      : "",
  );
  const [page, setPage] = useState(1);

  const query = useQuery({
    queryKey: ["purchase-requests", { status, page }],
    queryFn: () =>
      apiFetch<Page<PurchaseRequest>>(
        `/purchase-requests${buildQuery({
          page,
          page_size: 20,
          status,
        })}`,
      ),
    placeholderData: keepPreviousData,
  });

  const canApprove = user?.role === "ADMIN" || user?.role === "SUPER_ADMIN";

  return (
    <div className="animate-rise-in">
      <PageHeader
        eyebrow="Procurement"
        title="Purchase requests"
        description="Shortage requests raised against project BOMs. Open a request to review components, quantities, and procurement actions."
      />

      <AlertBanner tone="info" title="Procurement workflow">
        Pending → Approved → Ordered (unstarted projects pause as Awaiting
        Delivery) → Delivered (stock added to free inventory for manual Store
        allocation).
      </AlertBanner>

      <Card className="mt-5 mb-5 p-4">
        <div className="grid gap-3 sm:grid-cols-[220px_1fr] sm:items-end">
          <Field label="Status" htmlFor="purchase-status">
            <Select
              id="purchase-status"
              value={status}
              onChange={(event) => {
                setStatus(event.target.value as PurchaseRequestStatus | "");
                setPage(1);
              }}
            >
              <option value="">All requests</option>
              {STATUSES.map((item) => (
                <option key={item} value={item}>
                  {PURCHASE_STATUS_LABELS[item]}
                </option>
              ))}
            </Select>
          </Field>
          <p className="hidden pb-2 text-right text-[11px] text-slate-400 sm:block">
            {canApprove
              ? "Open a request to approve, reject, order, and receive it."
              : "You can raise requests from a project page and track their status here."}
          </p>
        </div>
      </Card>

      {query.isError ? (
        <AlertBanner
          tone="danger"
          title="Unable to load purchase requests"
          action={
            <Button variant="outline" size="sm" onClick={() => query.refetch()}>
              <RefreshCw className="h-3.5 w-3.5" />
              Retry
            </Button>
          }
        >
          {errorMessage(query.error)}
        </AlertBanner>
      ) : query.isLoading ? (
        <div className="space-y-2">
          {Array.from({ length: 6 }).map((_, index) => (
            <Skeleton key={index} className="h-20" />
          ))}
        </div>
      ) : !query.data?.items.length ? (
        <Card>
          <EmptyState
            icon={<ShoppingCart className="h-5 w-5" />}
            title="No purchase requests"
            description={
              status
                ? "No requests currently have this status."
                : "When a project BOM cannot be filled from stock, raise a request from the project page."
            }
            action={
              status ? (
                <Button variant="outline" size="sm" onClick={() => setStatus("")}>
                  Show all
                </Button>
              ) : undefined
            }
          />
        </Card>
      ) : (
        <Card className="overflow-hidden">
          <div className="flex items-center justify-between border-b border-slate-100 px-5 py-3">
            <p className="text-xs text-slate-500">
              {query.data.total} request{query.data.total === 1 ? "" : "s"}
            </p>
            <span className="hidden text-[11px] text-slate-400 sm:block">
              Newest first
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[980px] text-left text-sm">
              <thead className="bg-slate-50 text-[10px] font-semibold tracking-wide text-slate-500 uppercase">
                <tr>
                  <th className="px-5 py-3">Request</th>
                  <th className="px-5 py-3">Project</th>
                  <th className="px-5 py-3 text-right">Components</th>
                  <th className="px-5 py-3 text-right">Total qty</th>
                  <th className="px-5 py-3">Requested by</th>
                  <th className="px-5 py-3">Status</th>
                  <th className="px-5 py-3 text-right">Open</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {query.data.items.map((request) => {
                  const lines = requestLines(request);
                  const singleLine = lines.length === 1 ? lines[0] : null;
                  return (
                    <tr
                      key={request.id}
                      className="cursor-pointer align-top transition hover:bg-slate-50/80"
                      onClick={(event) => {
                        if (
                          (event.target as HTMLElement).closest(
                            "a, button, input, textarea, select",
                          )
                        ) {
                          return;
                        }
                        router.push(`/purchases/${request.id}`);
                      }}
                    >
                      <td className="px-5 py-3.5">
                        <span className="block font-medium text-slate-900">
                          {requestSummary(request)}
                        </span>
                        <span className="mt-0.5 block text-[11px] text-slate-500">
                          {singleLine ? (
                            <>
                              <span className="font-mono">{singleLine.item.sku}</span>
                              {" · "}
                              {singleLine.item.quantity_available} in stock
                            </>
                          ) : (
                            <>
                              {lines.length} component
                              {lines.length === 1 ? "" : "s"} consolidating shortages
                            </>
                          )}
                        </span>
                        {request.reason ? (
                          <p className="mt-1 line-clamp-2 max-w-64 text-[11px] text-slate-500">
                            “{request.reason}”
                          </p>
                        ) : null}
                      </td>
                      <td className="px-5 py-3.5">
                        <Link
                          href={`/projects/${request.project_id}`}
                          onClick={(event) => event.stopPropagation()}
                          className="inline-flex items-center gap-1 text-xs font-semibold text-[#0f5c73] hover:underline"
                        >
                          {request.project.name}
                          <ArrowRight className="h-3 w-3" />
                        </Link>
                        <p className="mt-0.5 text-[10px] text-slate-400">
                          {request.project.type === "RND" ? "R&D" : "Production"}
                        </p>
                      </td>
                      <td className="px-5 py-3.5 text-right font-semibold text-slate-900">
                        {lines.length}
                      </td>
                      <td className="px-5 py-3.5 text-right font-semibold text-slate-900">
                        {requestTotalQuantity(request)}
                      </td>
                      <td className="px-5 py-3.5">
                        <p className="text-xs text-slate-700">
                          {request.requester.name}
                        </p>
                        <p className="text-[10px] text-slate-400">
                          {formatDateTime(request.created_at)}
                        </p>
                      </td>
                      <td className="px-5 py-3.5">
                        <PurchaseStatusBadge status={request.status} />
                      </td>
                      <td className="px-5 py-3.5 text-right">
                        <Link
                          href={`/purchases/${request.id}`}
                          onClick={(event) => event.stopPropagation()}
                          className={buttonClass("outline", "sm")}
                        >
                          Open
                          <ChevronRight className="h-3.5 w-3.5" />
                        </Link>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <Pagination
            page={query.data.page}
            pages={query.data.pages}
            total={query.data.total}
            onPageChange={setPage}
          />
        </Card>
      )}
    </div>
  );
}
