"use client";

import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowRight,
  PackageCheck,
  RefreshCw,
  ShoppingCart,
  TriangleAlert,
} from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState, type ReactNode } from "react";

import {
  ProjectTypeBadge,
  PurchaseStatusBadge,
} from "@/components/badges";
import {
  PurchaseActionModal,
  PurchaseStatusActions,
  requestLines,
  requestSummary,
  requestTotalQuantity,
  type PurchaseActionState,
} from "@/components/purchase-requests";
import {
  AlertBanner,
  Button,
  Card,
  CardHeader,
  Skeleton,
} from "@/components/ui";
import { apiFetch, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { PurchaseRequest } from "@/lib/types";
import { formatDateTime, PURCHASE_STATUS_LABELS } from "@/lib/utils";

const STATUS_GUIDANCE: Record<
  PurchaseRequest["status"],
  { tone: "info" | "warning" | "success"; title: string; body: string }
> = {
  PENDING: {
    tone: "warning",
    title: "Awaiting approval",
    body: "An Admin must approve this request before it can be ordered.",
  },
  APPROVED: {
    tone: "info",
    title: "Approved — ready to order",
    body: "Mark the request as ordered once the supplier confirms the order. Unstarted projects pause as Awaiting Delivery until shortages are resolved.",
  },
  ORDERED: {
    tone: "info",
    title: "Ordered — awaiting delivery",
    body: "Received stock is added to free inventory and must then be allocated by Store personnel or an Admin. Production already in progress continues for its allocated units.",
  },
  DELIVERED: {
    tone: "success",
    title: "Delivered — stock received",
    body: "Stock was received and added to free inventory. Allocate it from the project BOM page before production can continue.",
  },
  REJECTED: {
    tone: "warning",
    title: "Rejected — request closed",
    body: "This request is closed. The project remains in Pending Inventory until the shortage is resolved another way.",
  },
};

export default function PurchaseDetailPage() {
  const params = useParams<{ id: string }>();
  const requestId = params.id;
  const { user } = useAuth();
  const [action, setAction] = useState<PurchaseActionState | null>(null);

  const query = useQuery({
    queryKey: ["purchase-request", requestId],
    queryFn: () => apiFetch<PurchaseRequest>(`/purchase-requests/${requestId}`),
    enabled: Boolean(requestId),
  });

  const canApprove = user?.role === "ADMIN" || user?.role === "SUPER_ADMIN";
  const request = query.data;

  if (query.isLoading) {
    return (
      <div>
        <Skeleton className="h-4 w-40" />
        <Skeleton className="mt-5 h-8 w-80" />
        <Skeleton className="mt-2 h-4 w-[30rem]" />
        <div className="mt-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 4 }).map((_, index) => (
            <Skeleton key={index} className="h-24" />
          ))}
        </div>
        <Skeleton className="mt-6 h-80" />
      </div>
    );
  }

  if (query.isError || !request) {
    return (
      <div>
        <Link
          href="/purchases"
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-500 transition hover:text-slate-900"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to purchase requests
        </Link>
        <AlertBanner
          tone="danger"
          title="Purchase request unavailable"
          action={
            <Button variant="outline" size="sm" onClick={() => query.refetch()}>
              <RefreshCw className="h-3.5 w-3.5" />
              Retry
            </Button>
          }
        >
          {errorMessage(query.error, "This purchase request could not be loaded.")}
        </AlertBanner>
      </div>
    );
  }

  const lines = requestLines(request);
  const totalQuantity = requestTotalQuantity(request);
  const guidance = STATUS_GUIDANCE[request.status];

  return (
    <div className="animate-rise-in">
      <Link
        href="/purchases"
        className="mb-4 inline-flex items-center gap-1.5 text-xs font-semibold text-slate-500 transition hover:text-slate-900"
      >
        <ArrowLeft className="h-3.5 w-3.5" />
        Back to purchase requests
      </Link>

      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <div className="mb-1 flex flex-wrap items-center gap-1.5">
            <PurchaseStatusBadge status={request.status} />
            <ProjectTypeBadge type={request.project.type} />
            <span className="text-[11px] font-semibold tracking-[0.14em] text-[#0f5c73] uppercase">
              Purchase request
            </span>
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            {requestSummary(request)}
          </h1>
          <p className="mt-1 max-w-3xl text-sm text-slate-500">
            Raised by {request.requester.name} on{" "}
            {formatDateTime(request.created_at)} for{" "}
            <Link
              href={`/projects/${request.project_id}`}
              className="font-semibold text-[#0f5c73] hover:underline"
            >
              {request.project.name}
            </Link>
            .
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="ghost"
            size="icon"
            onClick={() => query.refetch()}
            title="Refresh request"
          >
            <RefreshCw className="h-4 w-4" />
          </Button>
          <PurchaseStatusActions
            request={request}
            canApprove={Boolean(canApprove)}
            onAction={setAction}
            size="md"
          />
        </div>
      </div>

      <AlertBanner tone={guidance.tone} title={guidance.title}>
        {guidance.body}
      </AlertBanner>

      <div className="mt-5 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <DetailMetric
          icon={<ShoppingCart className="h-4 w-4" />}
          label="Components"
          value={String(lines.length)}
          hint="Shortage lines in this request"
        />
        <DetailMetric
          icon={<PackageCheck className="h-4 w-4" />}
          label="Total quantity"
          value={String(totalQuantity)}
          hint="Combined requested units"
        />
        <DetailMetric
          label="Status"
          value={PURCHASE_STATUS_LABELS[request.status]}
          hint={request.delivered_at ? "Delivered" : "Current procurement state"}
        />
        <DetailMetric
          label="Requested"
          value={formatDateTime(request.created_at)}
          hint={`By ${request.requester.name}`}
        />
      </div>

      <div className="mt-5 grid gap-6 xl:grid-cols-[1.6fr_1fr]">
        <div className="space-y-6">
          <Card>
            <CardHeader
              title="Requested components"
              description={`${lines.length} component${lines.length === 1 ? "" : "s"} · ${totalQuantity} total quantity`}
            />
            {lines.length === 0 ? (
              <div className="px-5 py-10 text-center text-sm text-slate-500">
                No component lines were recorded for this request.
              </div>
            ) : (
              <div className="max-h-[26rem] overflow-auto">
                <table className="w-full min-w-[560px] text-left text-sm">
                  <thead className="bg-slate-50 text-[10px] font-semibold tracking-wide text-slate-500 uppercase">
                    <tr>
                      <th className="px-5 py-3">Component</th>
                      <th className="px-3 py-3 text-right">In stock</th>
                      <th className="px-5 py-3 text-right">Requested</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {lines.map((line, index) => (
                      <tr key={line.id ?? `${line.item.id}-${index}`}>
                        <td className="px-5 py-3">
                          <p className="font-medium text-slate-900">
                            {line.item.name}
                          </p>
                          <p className="mt-0.5 font-mono text-[10px] text-slate-500">
                            {line.item.sku}
                          </p>
                        </td>
                        <td className="px-3 py-3 text-right text-xs tabular-nums text-slate-600">
                          {line.item.quantity_available}
                        </td>
                        <td className="px-5 py-3 text-right font-semibold tabular-nums text-slate-900">
                          {line.quantity}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                  <tfoot className="border-t border-slate-200 bg-slate-50/70">
                    <tr>
                      <td className="px-5 py-3 text-xs font-semibold text-slate-600">
                        Total
                      </td>
                      <td />
                      <td className="px-5 py-3 text-right text-sm font-bold tabular-nums text-slate-900">
                        {totalQuantity}
                      </td>
                    </tr>
                  </tfoot>
                </table>
              </div>
            )}
          </Card>

          <Card>
            <CardHeader title="Notes" />
            <div className="space-y-4 p-5">
              <NoteBlock label="Request reason" value={request.reason} />
              <NoteBlock label="Review note" value={request.review_note} />
              {request.status === "REJECTED" ? (
                <p className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
                  <TriangleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  This request is closed. Raise a new shortage request from the
                  project BOM if stock is still required.
                </p>
              ) : null}
            </div>
          </Card>
        </div>

        <div className="space-y-6">
          <Card>
            <CardHeader
              title="Request details"
              action={
                <Link
                  href={`/projects/${request.project_id}`}
                  className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#0f5c73] hover:underline"
                >
                  Open project
                  <ArrowRight className="h-3 w-3" />
                </Link>
              }
            />
            <dl className="space-y-3 p-5 text-xs">
              <DetailRow label="Project" value={request.project.name} />
              <DetailRow
                label="Project type"
                value={request.project.type === "RND" ? "R&D" : "Production"}
              />
              <DetailRow label="Requested by" value={request.requester.name} />
              <DetailRow
                label="Approved by"
                value={request.approver?.name ?? "Not approved yet"}
              />
              <DetailRow label="Created" value={formatDateTime(request.created_at)} />
              <DetailRow
                label="Approved"
                value={request.approved_at ? formatDateTime(request.approved_at) : "—"}
              />
              <DetailRow
                label="Ordered"
                value={request.ordered_at ? formatDateTime(request.ordered_at) : "—"}
              />
              <DetailRow
                label="Delivered"
                value={
                  request.delivered_at ? formatDateTime(request.delivered_at) : "—"
                }
              />
            </dl>
          </Card>

          <Card>
            <CardHeader title="Procurement workflow" />
            <ol className="space-y-3 p-5 text-xs text-slate-600">
              {(
                [
                  ["Pending", "Raised against a project BOM shortage."],
                  ["Approved", "Validated by an Admin."],
                  ["Ordered", "Supplier order placed; unstarted projects pause."],
                  ["Delivered", "Stock added to free inventory for Store allocation."],
                ] as const
              ).map(([label, description]) => (
                <li key={label} className="flex gap-2.5">
                  <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-slate-100 text-[10px] font-bold text-slate-600">
                    {label.charAt(0)}
                  </span>
                  <span>
                    <span className="font-semibold text-slate-800">{label}</span>
                    <span className="mt-0.5 block text-slate-500">
                      {description}
                    </span>
                  </span>
                </li>
              ))}
            </ol>
          </Card>
        </div>
      </div>

      <PurchaseActionModal state={action} onClose={() => setAction(null)} />
    </div>
  );
}

function DetailMetric({
  icon,
  label,
  value,
  hint,
}: {
  icon?: ReactNode;
  label: string;
  value: string;
  hint: string;
}) {
  return (
    <Card className="p-4">
      <div className="flex items-center gap-2 text-[11px] font-semibold tracking-wide text-slate-500 uppercase">
        {icon}
        {label}
      </div>
      <p className="mt-1.5 text-lg font-bold text-slate-900">{value}</p>
      <p className="mt-0.5 text-[11px] text-slate-500">{hint}</p>
    </Card>
  );
}

function DetailRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-start justify-between gap-3 border-b border-slate-100 pb-2.5 last:border-0 last:pb-0">
      <dt className="shrink-0 text-slate-500">{label}</dt>
      <dd className="text-right font-medium text-slate-800">{value}</dd>
    </div>
  );
}

function NoteBlock({ label, value }: { label: string; value: string | null }) {
  return (
    <div>
      <p className="text-[11px] font-semibold tracking-wide text-slate-500 uppercase">
        {label}
      </p>
      <p className="mt-1 whitespace-pre-wrap text-sm leading-6 text-slate-700">
        {value?.trim() || "—"}
      </p>
    </div>
  );
}
