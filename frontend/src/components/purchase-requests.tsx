"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Check,
  Clock3,
  PackageCheck,
  Truck,
  X,
} from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Button, Field, Modal, Textarea } from "@/components/ui";
import { apiFetch, errorMessage } from "@/lib/api";
import type { PurchaseRequest } from "@/lib/types";

export type PurchaseActionKind = "approve" | "reject" | "order" | "deliver";

export type PurchaseActionState = {
  kind: PurchaseActionKind;
  request: PurchaseRequest;
};

export type RequestLine = {
  id: string;
  item: NonNullable<PurchaseRequest["item"]>;
  quantity: number;
};

export function requestLines(request: PurchaseRequest): RequestLine[] {
  if (request.items.length > 0) {
    return request.items.map((line) => ({
      id: line.id,
      item: line.item,
      quantity: line.quantity,
    }));
  }
  if (request.item) {
    return [
      {
        id: request.item.id,
        item: request.item,
        quantity: request.quantity ?? 0,
      },
    ];
  }
  return [];
}

export function requestTotalQuantity(request: PurchaseRequest) {
  return requestLines(request).reduce((total, line) => total + line.quantity, 0);
}

export function requestSummary(request: PurchaseRequest) {
  const lines = requestLines(request);
  if (lines.length === 0) return "No items";
  if (lines.length === 1) return lines[0].item.name;
  return `${lines.length} shortage components`;
}

export function PurchaseStatusActions({
  request,
  canApprove,
  onAction,
  size = "sm",
}: {
  request: PurchaseRequest;
  canApprove: boolean;
  onAction: (state: PurchaseActionState) => void;
  size?: "sm" | "md";
}) {
  if (!canApprove) return null;

  return (
    <div className="flex flex-wrap items-center justify-end gap-1.5">
      {request.status === "PENDING" ? (
        <>
          <Button
            variant="success"
            size={size}
            onClick={() => onAction({ kind: "approve", request })}
          >
            <Check className="h-3.5 w-3.5" />
            Approve
          </Button>
          <Button
            variant="outline"
            size={size}
            onClick={() => onAction({ kind: "reject", request })}
          >
            <X className="h-3.5 w-3.5" />
            Reject
          </Button>
        </>
      ) : null}
      {request.status === "APPROVED" ? (
        <>
          <Button
            variant="primary"
            size={size}
            onClick={() => onAction({ kind: "order", request })}
          >
            <Truck className="h-3.5 w-3.5" />
            Mark ordered
          </Button>
          <Button
            variant="outline"
            size={size}
            onClick={() => onAction({ kind: "reject", request })}
          >
            <X className="h-3.5 w-3.5" />
            Reject
          </Button>
        </>
      ) : null}
      {request.status === "ORDERED" ? (
        <Button
          variant="success"
          size={size}
          onClick={() => onAction({ kind: "deliver", request })}
        >
          <PackageCheck className="h-3.5 w-3.5" />
          Mark delivered
        </Button>
      ) : null}
      {request.status === "DELIVERED" ? (
        <span className="inline-flex items-center gap-1 text-[10px] font-medium text-emerald-700">
          <PackageCheck className="h-3.5 w-3.5" />
          Complete
        </span>
      ) : null}
      {request.status === "REJECTED" ? (
        <span className="inline-flex items-center gap-1 text-[10px] font-medium text-slate-400">
          <Clock3 className="h-3.5 w-3.5" />
          Closed
        </span>
      ) : null}
    </div>
  );
}

export function PurchaseActionModal({
  state,
  onClose,
}: {
  state: PurchaseActionState | null;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: () => {
      if (!state) throw new Error("No request selected");
      if (state.kind === "approve") {
        return apiFetch<PurchaseRequest>(
          `/purchase-requests/${state.request.id}/approve`,
          {
            method: "POST",
            body: JSON.stringify({ review_note: note.trim() || null }),
          },
        );
      }
      if (state.kind === "reject") {
        return apiFetch<PurchaseRequest>(
          `/purchase-requests/${state.request.id}/reject`,
          {
            method: "POST",
            body: JSON.stringify({ reason: note.trim() || null }),
          },
        );
      }
      if (state.kind === "order") {
        return apiFetch<PurchaseRequest>(
          `/purchase-requests/${state.request.id}/order`,
          {
            method: "POST",
            body: JSON.stringify({ delay_reason: note }),
          },
        );
      }
      return apiFetch<PurchaseRequest>(
        `/purchase-requests/${state.request.id}/deliver`,
        { method: "POST" },
      );
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["purchase-requests"] });
      void queryClient.invalidateQueries({ queryKey: ["purchase-request"] });
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      void queryClient.invalidateQueries({ queryKey: ["project"] });
      void queryClient.invalidateQueries({ queryKey: ["inventory"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      toast.success(successMessage(state?.kind));
      close();
    },
    onError: (mutationError) => {
      const message = errorMessage(mutationError);
      setError(message);
      toast.error(message);
    },
  });

  function close() {
    setNote("");
    setError(null);
    onClose();
  }

  function submit() {
    setError(null);
    if (state?.kind === "order" && note.trim().length < 5) {
      setError("A delay reason of at least 5 characters is required.");
      return;
    }
    mutation.mutate();
  }

  const copy = state ? modalCopy[state.kind] : modalCopy.approve;

  return (
    <Modal
      open={Boolean(state)}
      onClose={close}
      title={copy.title}
      description={
        state ? `${requestSummary(state.request)} · ${state.request.project.name}` : ""
      }
      size="sm"
      footer={
        <>
          <Button variant="outline" onClick={close} disabled={mutation.isPending}>
            Cancel
          </Button>
          <Button
            variant={copy.buttonVariant}
            onClick={submit}
            loading={mutation.isPending}
          >
            {copy.button}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <p className="text-sm leading-6 text-slate-600">{copy.body}</p>
        {state?.kind === "order" ? (
          <Field
            label="Delay reason"
            htmlFor="delay-reason"
            hint="Recorded on the project and shown as Awaiting Delivery."
            required
          >
            <Textarea
              id="delay-reason"
              value={note}
              onChange={(event) => setNote(event.target.value)}
              placeholder="e.g. Supplier lead time for the power module"
            />
          </Field>
        ) : null}
        {state?.kind === "approve" || state?.kind === "reject" ? (
          <Field
            label="Review note (optional)"
            htmlFor="review-note"
            hint={
              state.kind === "approve"
                ? "Optional approval context for the requester."
                : "Explain why this request is being rejected."
            }
          >
            <Textarea
              id="review-note"
              value={note}
              onChange={(event) => setNote(event.target.value)}
              placeholder={
                state.kind === "approve"
                  ? "e.g. Validated against the production schedule"
                  : "e.g. Use the alternate approved supplier"
              }
              maxLength={2000}
            />
          </Field>
        ) : null}
        {error ? (
          <p className="rounded-lg bg-red-50 px-3 py-2 text-xs font-medium text-red-700">
            {error}
          </p>
        ) : null}
      </div>
    </Modal>
  );
}

function successMessage(kind?: PurchaseActionKind) {
  if (kind === "approve") return "Purchase request approved";
  if (kind === "reject") return "Purchase request rejected";
  if (kind === "order") {
    return "Request marked as ordered. Unstarted projects pause while awaiting delivery.";
  }
  return "Delivery recorded. Received stock is now available for Store allocation.";
}

const modalCopy: Record<
  PurchaseActionKind,
  {
    title: string;
    body: string;
    button: string;
    buttonVariant: "primary" | "danger" | "success";
  }
> = {
  approve: {
    title: "Approve purchase request",
    body: "Approval confirms the shortage is valid and can include an optional review note. The request can then be marked as ordered.",
    button: "Approve request",
    buttonVariant: "success",
  },
  reject: {
    title: "Reject purchase request",
    body: "Rejection closes the request. The project will remain in Pending Inventory until the shortage is resolved.",
    button: "Reject request",
    buttonVariant: "danger",
  },
  order: {
    title: "Mark as ordered",
    body: "Unstarted projects pause as Awaiting Delivery and record the delay reason below. Production already in progress keeps running for its allocated units.",
    button: "Confirm order",
    buttonVariant: "primary",
  },
  deliver: {
    title: "Confirm delivery",
    body: "Received quantity is added to free inventory. Stock is not allocated automatically; Store personnel or an Admin must allocate it to the project BOM.",
    button: "Confirm delivery",
    buttonVariant: "success",
  },
};
