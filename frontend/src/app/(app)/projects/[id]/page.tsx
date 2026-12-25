"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  CalendarClock,
  CheckCircle2,
  ChevronRight,
  Circle,
  ClipboardCheck,
  Download,
  FileText,
  History,
  Layers,
  PackageCheck,
  Paperclip,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  ShieldCheck,
  ShoppingCart,
  Upload,
  Users,
} from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useRef, useState, type ChangeEvent, type ReactNode } from "react";
import { toast } from "sonner";

import {
  DepartmentBadge,
  PriorityBadge,
  ProjectStatusBadge,
  ProjectTypeBadge,
  PurchaseStatusBadge,
} from "@/components/badges";
import {
  AlertBanner,
  Avatar,
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  PageHeader,
  ProgressBar,
  Skeleton,
  Modal,
} from "@/components/ui";
import { apiFetch, apiUrl, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { loadAllBoms, loadAllInventory } from "@/lib/loaders";
import type {
  Attachment,
  Page,
  ProductionStage,
  ProgressLog,
  Project,
  ProjectStatus,
  PurchaseRequest,
  UserSummary,
} from "@/lib/types";
import {
  cn,
  formatBytes,
  formatDate,
  formatDateTime,
  isPastDate,
  pluralise,
  projectBomName,
  PRODUCTION_STAGE_LABELS,
  PROJECT_STATUS_LABELS,
} from "@/lib/utils";

import {
  AllocateStockModal,
  AttachBomModal,
  BomDetailsModal,
  BomModal,
  CompleteProjectModal,
  EditProjectModal,
  EstimateModal,
  MembersModal,
  ProgressModal,
  RequestShortageModal,
  StageProgressModal,
} from "./project-modals";

function productionFlowSteps(project: Project): ProjectStatus[] {
  const includeVerification =
    project.status === "BOM_VERIFICATION" ||
    (project.status === "AWAITING_DELIVERY" &&
      project.paused_from_status === "BOM_VERIFICATION");
  const includePreparation =
    includeVerification ||
    project.status === "BOM_PREPARATION" ||
    (project.status === "AWAITING_DELIVERY" &&
      project.paused_from_status === "BOM_PREPARATION") ||
    project.bom_id === null;
  const steps: ProjectStatus[] = [];
  if (includeVerification) steps.push("BOM_VERIFICATION");
  if (includePreparation) steps.push("BOM_PREPARATION");
  steps.push(
    "PENDING_INVENTORY",
    "READY_FOR_PRODUCTION",
    "IN_PRODUCTION",
    "TESTING",
    "QUALITY",
    "DISPATCH",
    "COMPLETED",
  );
  return steps;
}

const ALLOCATABLE_PROJECT_STATUSES: ProjectStatus[] = [
  "PENDING_INVENTORY",
  "AWAITING_DELIVERY",
  "IN_PRODUCTION",
  "TESTING",
  "QUALITY",
  "DISPATCH",
];

const SHORTAGE_REQUEST_STATUSES: ProjectStatus[] = [
  "PENDING_INVENTORY",
  "AWAITING_DELIVERY",
  "IN_PRODUCTION",
  "TESTING",
  "QUALITY",
  "DISPATCH",
  "IN_TESTING",
];

const PRODUCTION_BOM_STATUSES: ProjectStatus[] = [
  "BOM_VERIFICATION",
  "BOM_PREPARATION",
  "PENDING_INVENTORY",
];

export default function ProjectDetailPage() {
  const params = useParams<{ id: string }>();
  const projectId = params.id;
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [progressPage, setProgressPage] = useState(1);
  const [editOpen, setEditOpen] = useState(false);
  const [membersOpen, setMembersOpen] = useState(false);
  const [bomOpen, setBomOpen] = useState(false);
  const [bomDetailsOpen, setBomDetailsOpen] = useState(false);
  const [attachBomOpen, setAttachBomOpen] = useState(false);
  const [stageProgressStage, setStageProgressStage] =
    useState<ProductionStage | null>(null);
  const [progressOpen, setProgressOpen] = useState(false);
  const [completeOpen, setCompleteOpen] = useState(false);
  const [startConfirmOpen, setStartConfirmOpen] = useState(false);
  const [estimateOpen, setEstimateOpen] = useState(false);
  const [allocateOpen, setAllocateOpen] = useState(false);
  const [shortageRequest, setShortageRequest] = useState<{
    itemId?: string;
    title: string;
    description: string;
  } | null>(null);

  const projectQuery = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => apiFetch<Project>(`/projects/${projectId}`),
    enabled: Boolean(projectId),
  });

  const project = projectQuery.data;
  const isAdmin = user?.role === "ADMIN" || user?.role === "SUPER_ADMIN";
  const isMember = Boolean(
    user && project?.members.some((member) => member.user.id === user.id),
  );
  const isRndAssignee = Boolean(
    user && project?.type === "RND" && project.assignee_id === user.id,
  );
  const isStoreUser = user?.department === "store";
  const canAct = Boolean(isAdmin || isMember || isRndAssignee);
  const canEditEstimate = Boolean(
    isAdmin || (isMember && !project?.estimated_completion_edited_by_member),
  );

  const usersQuery = useQuery({
    queryKey: ["users", "options"],
    queryFn: () => apiFetch<UserSummary[]>("/users/options"),
    enabled: isAdmin,
  });

  const inventoryQuery = useQuery({
    queryKey: ["inventory", "all-options"],
    queryFn: loadAllInventory,
    enabled: isAdmin,
  });

  const bomsQuery = useQuery({
    queryKey: ["boms", "all-options"],
    queryFn: loadAllBoms,
    enabled: isAdmin,
  });

  const attachmentsQuery = useQuery({
    queryKey: ["attachments", projectId],
    queryFn: () => apiFetch<Attachment[]>(`/projects/${projectId}/attachments`),
    enabled: Boolean(project) && canAct,
  });

  const progressQuery = useQuery({
    queryKey: ["progress", projectId, progressPage],
    queryFn: () =>
      apiFetch<Page<ProgressLog>>(
        `/projects/${projectId}/progress-logs?page=${progressPage}&page_size=10`,
      ),
    enabled: Boolean(project),
  });

  const purchasesQuery = useQuery({
    queryKey: ["purchase-requests", { projectId, page: 1 }],
    queryFn: () =>
      apiFetch<Page<PurchaseRequest>>(
        `/purchase-requests?project_id=${projectId}&page=1&page_size=100`,
      ),
    enabled: Boolean(project),
  });

  const startProduction = useMutation({
    mutationFn: () =>
      apiFetch<Project>(`/projects/${projectId}/start-production`, {
        method: "POST",
      }),
    onSuccess: () => {
      refreshProject();
      setStartConfirmOpen(false);
      toast.success("Production started. Stage quantities are now tracked.");
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const verifyBom = useMutation({
    mutationFn: () =>
      apiFetch<Project>(`/projects/${projectId}/verify-bom`, {
        method: "POST",
      }),
    onSuccess: (updated) => {
      refreshProject();
      if (updated.status === "PENDING_INVENTORY") {
        toast.success(
          "BOM verified and sent to Store for inventory allocation.",
        );
      } else {
        toast.success("BOM verified. Add BOM lines to continue.");
      }
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const createShortageRequest = useMutation({
    mutationFn: (reason: string) =>
      apiFetch<PurchaseRequest>(
        `/projects/${projectId}/purchase-requests/shortages`,
        {
          method: "POST",
          body: JSON.stringify({ reason: reason.trim() || null }),
        },
      ),
    onSuccess: (request) => {
      refreshProject();
      void queryClient.invalidateQueries({ queryKey: ["purchase-requests"] });
      setShortageRequest(null);
      const count = request.items.length;
      toast.success(
        `Consolidated purchase request raised for ${count} shortage component${count === 1 ? "" : "s"}`,
      );
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const createRequest = useMutation({
    mutationFn: ({ itemId, reason }: { itemId: string; reason: string }) =>
      apiFetch<PurchaseRequest>(`/projects/${projectId}/purchase-requests`, {
        method: "POST",
        body: JSON.stringify({
          item_id: itemId,
          reason: reason.trim() || null,
        }),
      }),
    onSuccess: () => {
      refreshProject();
      void queryClient.invalidateQueries({ queryKey: ["purchase-requests"] });
      setShortageRequest(null);
      toast.success("Purchase request raised for the full remaining shortage");
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const upload = useMutation({
    mutationFn: (file: File) => {
      const formData = new FormData();
      formData.append("file", file);
      return apiFetch<Attachment>(`/projects/${projectId}/attachments`, {
        method: "POST",
        body: formData,
      });
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: ["attachments", projectId],
      });
      toast.success("Attachment uploaded");
      if (fileInputRef.current) fileInputRef.current.value = "";
    },
    onError: (error) => {
      toast.error(errorMessage(error));
      if (fileInputRef.current) fileInputRef.current.value = "";
    },
  });

  function refreshProject() {
    void queryClient.invalidateQueries({ queryKey: ["project", projectId] });
    void queryClient.invalidateQueries({ queryKey: ["projects"] });
    void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
    void queryClient.invalidateQueries({ queryKey: ["inventory"] });
    void queryClient.invalidateQueries({ queryKey: ["progress", projectId] });
    void queryClient.invalidateQueries({
      queryKey: ["purchase-requests"],
    });
  }

  function performRefresh() {
    refreshProject();
    void queryClient.invalidateQueries({
      queryKey: ["attachments", projectId],
    });
    toast.success("Project data refreshed");
  }

  function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (file) upload.mutate(file);
  }

  if (projectQuery.isLoading) {
    return (
      <div>
        <Skeleton className="h-5 w-32" />
        <Skeleton className="mt-4 h-9 w-96" />
        <Skeleton className="mt-2 h-4 w-[32rem]" />
        <div className="mt-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 4 }).map((_, index) => (
            <Skeleton key={index} className="h-28" />
          ))}
        </div>
        <Skeleton className="mt-6 h-96" />
      </div>
    );
  }

  if (projectQuery.isError || !project) {
    return (
      <div>
        <Link
          href="/projects"
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-500 hover:text-slate-900"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to projects
        </Link>
        <AlertBanner
          tone="danger"
          title="Project unavailable"
          action={
            <Button
              variant="outline"
              size="sm"
              onClick={() => projectQuery.refetch()}
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Retry
            </Button>
          }
        >
          {errorMessage(
            projectQuery.error,
            "This project could not be loaded.",
          )}
        </AlertBanner>
      </div>
    );
  }

  const isProduction = project.type === "PRODUCTION";
  const isRnd = project.type === "RND";
  const hasBomLines = project.bom_lines.length > 0;
  const purchaseTotal = purchasesQuery.data?.total ?? 0;
  const sortedStages = [...project.stages].sort(
    (left, right) => left.sequence - right.sequence,
  );
  const dispatchStage = sortedStages.find(
    (stage) => stage.stage === "DISPATCH",
  );
  const dispatchComplete = dispatchStage
    ? dispatchStage.is_completed
    : project.completed_quantity >= project.quantity;

  const canEditBom =
    isAdmin &&
    (isProduction
      ? PRODUCTION_BOM_STATUSES.includes(project.status) && purchaseTotal === 0
      : project.status !== "COMPLETED");
  const canAttachBom =
    isAdmin &&
    project.bom_id === null &&
    (isProduction
      ? PRODUCTION_BOM_STATUSES.includes(project.status) && purchaseTotal === 0
      : project.status !== "COMPLETED");
  const canVerifyBom =
    isAdmin && isProduction && PRODUCTION_BOM_STATUSES.includes(project.status);
  const canLogRndProgress =
    isRnd &&
    project.status === "IN_PROGRESS" &&
    Boolean(user) &&
    (isAdmin || isRndAssignee);
  const canLogStageFor = (stage: Project["stages"][number]) =>
    isProduction &&
    project.status !== "COMPLETED" &&
    Boolean(
      isAdmin ||
      isMember ||
      (user?.department && user.department === stage.department),
    );
  const canComplete =
    isAdmin && (isRnd ? project.status === "IN_PROGRESS" : dispatchComplete);

  const canManageStore =
    isProduction && Boolean(isAdmin || isMember || isStoreUser);

  const openRequestsByItem = new Map<string, number>();
  for (const request of purchasesQuery.data?.items ?? []) {
    if (!["PENDING", "APPROVED", "ORDERED"].includes(request.status)) continue;
    const lines =
      request.items.length > 0
        ? request.items.map((line) => ({
            itemId: line.item.id,
            quantity: line.quantity,
          }))
        : request.item
          ? [{ itemId: request.item.id, quantity: request.quantity ?? 0 }]
          : [];
    for (const line of lines) {
      openRequestsByItem.set(
        line.itemId,
        (openRequestsByItem.get(line.itemId) ?? 0) + line.quantity,
      );
    }
  }

  const unrequestedShortageByLine = new Map(
    project.bom_lines.map((line) => [
      line.item.id,
      Math.max(
        line.quantity_required -
          line.quantity_allocated -
          line.item.quantity_available -
          (openRequestsByItem.get(line.item.id) ?? 0),
        0,
      ),
    ]),
  );
  const totalRemainingShortage = Array.from(
    unrequestedShortageByLine.values(),
  ).reduce((total, quantity) => total + quantity, 0);
  const canAllocateStock =
    Boolean(isAdmin || isStoreUser) &&
    ALLOCATABLE_PROJECT_STATUSES.includes(project.status) &&
    hasBomLines &&
    project.bom_lines.some(
      (line) =>
        line.quantity_allocated < line.quantity_required &&
        line.item.quantity_available > 0,
    );
  const canRaiseShortage =
    canManageStore &&
    SHORTAGE_REQUEST_STATUSES.includes(project.status) &&
    hasBomLines &&
    totalRemainingShortage > 0;
  const shortageBomLines = project.bom_lines.filter(
    (line) => line.quantity_shortage > 0,
  );
  const coveredBomLineCount = project.bom_lines.filter(
    (line) => line.quantity_allocated >= line.quantity_required,
  ).length;
  const openShortageRequestQuantity = project.bom_lines.reduce(
    (total, line) => total + (openRequestsByItem.get(line.item.id) ?? 0),
    0,
  );
  const totalRequiredQuantity = project.bom_lines.reduce(
    (total, line) => total + line.quantity_required,
    0,
  );
  const totalAllocatedQuantity = project.bom_lines.reduce(
    (total, line) => total + line.quantity_allocated,
    0,
  );

  const bomStateValue = !hasBomLines
    ? "No BOM"
    : project.is_inventory_ready
      ? "Ready"
      : "Shortages";
  const bomStateHint = !hasBomLines
    ? isProduction
      ? "BOM preparation required"
      : "No material list yet"
    : project.is_inventory_ready
      ? "All BOM lines allocated"
      : `${pluralise(project.shortage_count, "BOM line")} short`;
  const bomStateTone = !hasBomLines
    ? "bg-slate-100 text-slate-600"
    : project.is_inventory_ready
      ? "bg-emerald-50 text-emerald-700"
      : "bg-amber-50 text-amber-700";

  const bomCardDescription = isProduction
    ? !hasBomLines
      ? project.bom_id
        ? "Add BOM lines, then verify the BOM to continue to inventory allocation."
        : "Attach a BOM template or add lines during BOM preparation."
      : project.is_inventory_ready
        ? "Every required item is fully allocated."
        : "Store or Admin can allocate available stock for whole or partial units or raise one consolidated purchase request for remaining shortages."
    : !hasBomLines
      ? "BOM is optional for R&D projects; attach a template or add lines any time before completion."
      : project.is_inventory_ready
        ? "All listed materials are allocated."
        : "Raise a purchase request for remaining shortages.";

  const rndFlow: ProjectStatus[] = ["IN_PROGRESS", "COMPLETED"];
  const flowSteps = isRnd ? rndFlow : productionFlowSteps(project);
  let flowStatus: ProjectStatus = project.status;
  if (!isRnd) {
    if (flowStatus === "AWAITING_DELIVERY") {
      flowStatus = project.paused_from_status ?? "READY_FOR_PRODUCTION";
    }
    if (flowStatus === "IN_TESTING") flowStatus = "TESTING";
  }
  const flowIndex = flowSteps.includes(flowStatus)
    ? flowSteps.indexOf(flowStatus)
    : 0;

  const stageRowForModal = stageProgressStage
    ? sortedStages.find((stage) => stage.stage === stageProgressStage)
    : undefined;

  const canStartProduction =
    isAdmin &&
    isProduction &&
    (project.status === "READY_FOR_PRODUCTION" ||
      (project.status === "PENDING_INVENTORY" &&
        project.allocated_units > 0));

  const showWorkflowFooter =
    isRnd ||
    Boolean(canComplete) ||
    canStartProduction ||
    (isProduction &&
      !isAdmin &&
      (project.status === "READY_FOR_PRODUCTION" ||
        (project.status === "PENDING_INVENTORY" &&
          project.allocated_units > 0) ||
        project.status === "IN_PRODUCTION")) ||
    project.status === "COMPLETED";

  return (
    <div className="animate-rise-in">
      <Link
        href="/projects"
        className="mb-4 inline-flex items-center gap-1.5 text-xs font-semibold text-slate-500 transition hover:text-slate-900"
      >
        <ArrowLeft className="h-3.5 w-3.5" />
        Back to projects
      </Link>

      <PageHeader
        eyebrow={
          <span className="flex flex-wrap items-center gap-1.5">
            <ProjectTypeBadge type={project.type} />
            <PriorityBadge priority={project.priority} />
            <ProjectStatusBadge status={project.status} />
          </span>
        }
        title={project.name}
        description={project.description || "No project description."}
        actions={
          <>
            <Button
              variant="ghost"
              size="icon"
              onClick={performRefresh}
              title="Refresh"
            >
              <RefreshCw className="h-4 w-4" />
            </Button>
            {isAdmin ? (
              <>
                <Button variant="outline" onClick={() => setMembersOpen(true)}>
                  <Users className="h-4 w-4" />
                  Manage team
                </Button>
                <Button variant="outline" onClick={() => setEditOpen(true)}>
                  <Pencil className="h-4 w-4" />
                  Edit project
                </Button>
              </>
            ) : null}
            {project && canEditEstimate ? (
              <Button variant="outline" onClick={() => setEstimateOpen(true)}>
                <CalendarClock className="h-4 w-4" />
                {project.estimated_completion_date
                  ? "Revise estimate"
                  : "Set estimate"}
              </Button>
            ) : null}
            {!isAdmin && project?.estimated_completion_edited_by_member ? (
              <span className="text-[11px] text-slate-400">
                Estimate locked
              </span>
            ) : null}
          </>
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <SummaryCard
          icon={ClipboardCheck}
          label="Progress"
          value={
            isProduction
              ? `${project.progress_percent}%`
              : project.status === "COMPLETED"
                ? "100%"
                : project.progress_percent > 0
                  ? `${project.progress_percent}%`
                  : "In progress"
          }
          hint={
            isProduction
              ? `${project.completed_quantity} / ${project.quantity} units completed`
              : `Update-based tracking · ${project.assignee?.name ?? "Unassigned"}`
          }
        >
          {project.progress_percent > 0 ? (
            <ProgressBar value={project.progress_percent} className="mt-3" />
          ) : null}
        </SummaryCard>
        <SummaryCard
          icon={CalendarClock}
          label="Deadline"
          value={formatDate(project.end_date, "Not set")}
          hint={
            project.end_date
              ? isPastDate(project.end_date) && project.status !== "COMPLETED"
                ? "Deadline has passed"
                : `Starts ${formatDate(project.start_date, "not set")}`
              : "Add a deadline from Edit project"
          }
          tone={
            isPastDate(project.end_date) && project.status !== "COMPLETED"
              ? "bg-red-50 text-red-700"
              : "bg-sky-50 text-sky-700"
          }
        />
        <SummaryCard
          icon={PackageCheck}
          label="BOM & inventory"
          value={bomStateValue}
          hint={bomStateHint}
          tone={bomStateTone}
        />
        {isProduction ? (
          <SummaryCard
            icon={Users}
            label="Team"
            value={String(project.members.length)}
            hint={`Created by ${project.creator.name}`}
            tone="bg-violet-50 text-violet-700"
          />
        ) : (
          <SummaryCard
            icon={Users}
            label="Assignee"
            value={project.assignee?.name ?? "Unassigned"}
            hint={`Created by ${project.creator.name}`}
            tone="bg-violet-50 text-violet-700"
          />
        )}
      </div>

      {project.status === "AWAITING_DELIVERY" ? (
        <AlertBanner
          tone="warning"
          title="Production paused — awaiting delivery"
          action={
            <Link
              href="/purchases?status=ORDERED"
              className="text-xs font-semibold underline"
            >
              View ordered requests
            </Link>
          }
        >
          {project.delay_reason || "No delay reason recorded."} The project will
          resume once open requests are closed and stock is allocated by the
          Store team.
        </AlertBanner>
      ) : null}

      <div className="mt-5 grid gap-6 xl:grid-cols-[1.55fr_1fr]">
        <div className="space-y-6">
          <Card>
            <CardHeader
              title={
                <span className="flex flex-wrap items-center gap-2">
                  Bill of materials &amp; inventory
                  {isProduction ? (
                    project.bom ? (
                      <Badge className="border-sky-200 bg-sky-50 text-sky-700">
                        {project.bom.name}
                      </Badge>
                    ) : (
                      <Badge className="border-slate-200 bg-slate-50 text-slate-500">
                        No template attached
                      </Badge>
                    )
                  ) : (
                    <Badge className="border-sky-200 bg-sky-50 text-sky-700">
                      {projectBomName(project)}
                    </Badge>
                  )}
                </span>
              }
              description={bomCardDescription}
              action={
                <div className="flex flex-wrap items-center gap-2">
                  {canAllocateStock ? (
                    <Button
                      variant="primary"
                      size="sm"
                      onClick={() => setAllocateOpen(true)}
                      title="Allocate available stock for whole units or a partial production batch"
                    >
                      <PackageCheck className="h-3.5 w-3.5" />
                      Allocate stock
                    </Button>
                  ) : isAdmin && canVerifyBom ? (
                    <Button
                      variant="primary"
                      size="sm"
                      onClick={() => verifyBom.mutate()}
                      loading={verifyBom.isPending}
                      disabled={!hasBomLines || verifyBom.isPending}
                      title={
                        hasBomLines
                          ? "Verify BOM and send to Store for inventory allocation"
                          : "Add BOM lines or attach a template first"
                      }
                    >
                      <ShieldCheck className="h-3.5 w-3.5" />
                      Verify BOM
                    </Button>
                  ) : null}
                  {canRaiseShortage ? (
                    <Button
                      variant={canAllocateStock ? "outline" : "primary"}
                      size="sm"
                      onClick={() =>
                        setShortageRequest({
                          title: "Request all shortages",
                          description: project.name,
                        })
                      }
                      loading={createShortageRequest.isPending}
                      disabled={
                        createShortageRequest.isPending ||
                        purchasesQuery.isLoading
                      }
                      title="Raise one consolidated purchase request covering every remaining shortage component"
                    >
                      <ShoppingCart className="h-3.5 w-3.5" />
                      Request all shortages
                    </Button>
                  ) : null}
                </div>
              }
            />
            {!hasBomLines ? (
              <EmptyState
                icon={<PackageCheck className="h-5 w-5" />}
                title={
                  isProduction ? "No BOM lines yet" : "No material requirements"
                }
                description={
                  isProduction
                    ? project.bom_id
                      ? "Add BOM lines with Edit BOM, then verify the BOM to continue to inventory allocation."
                      : "Attach a BOM template or add lines with Edit BOM during BOM preparation. Production can start once the BOM is verified and inventory is allocated."
                    : "BOM is optional for R&D. Attach a template or add direct material lines if procurement is needed."
                }
                action={
                  isAdmin && (canAttachBom || canEditBom) ? (
                    <div className="flex flex-wrap justify-center gap-2">
                      {canAttachBom ? (
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => setAttachBomOpen(true)}
                          disabled={bomsQuery.isLoading}
                        >
                          <Layers className="h-3.5 w-3.5" />
                          Attach BOM template
                        </Button>
                      ) : null}
                      {canEditBom ? (
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => setBomOpen(true)}
                          disabled={inventoryQuery.isLoading}
                        >
                          <Pencil className="h-3.5 w-3.5" />
                          Edit BOM
                        </Button>
                      ) : null}
                    </div>
                  ) : undefined
                }
              />
            ) : (
              <div className="p-5">
                <button
                  type="button"
                  onClick={() => setBomDetailsOpen(true)}
                  className="group flex w-full items-center justify-between gap-3 text-left"
                >
                  <span className="flex min-w-0 items-center gap-3">
                    <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-sky-50 text-sky-700">
                      <PackageCheck className="h-4 w-4" />
                    </span>
                    <span className="min-w-0">
                      <span className="block truncate text-sm font-semibold text-slate-900">
                        {projectBomName(project)}
                      </span>
                      <span className="mt-0.5 block text-xs text-slate-500">
                        {project.bom_lines.length} component
                        {project.bom_lines.length === 1 ? "" : "s"} ·{" "}
                        {coveredBomLineCount} of {project.bom_lines.length}{" "}
                        covered · {totalAllocatedQuantity}/
                        {totalRequiredQuantity} qty allocated ·{" "}
                        {shortageBomLines.length} short
                        {openShortageRequestQuantity > 0
                          ? ` · ${openShortageRequestQuantity} qty requested`
                          : ""}
                      </span>
                    </span>
                  </span>
                  <span className="inline-flex shrink-0 items-center gap-1 text-xs font-semibold text-[#0f5c73] group-hover:underline">
                    View components
                    <ChevronRight className="h-4 w-4 transition group-hover:translate-x-0.5" />
                  </span>
                </button>
              </div>
            )}
          </Card>

          {isProduction ? (
            <Card>
              <CardHeader
                title="Production stages"
                description={
                  sortedStages.length > 0
                    ? `${project.completed_quantity} of ${project.quantity} units completed through Packaging`
                    : "Stage quantity tracking begins when production starts"
                }
                action={
                  sortedStages.length > 0 ? (
                    <Badge className="border-indigo-200 bg-indigo-50 text-indigo-700">
                      {project.completed_quantity}/{project.quantity} units
                    </Badge>
                  ) : undefined
                }
              />
              {sortedStages.length === 0 ? (
                <EmptyState
                  icon={<ClipboardCheck className="h-5 w-5" />}
                  title="Production has not started"
                  description={
                    project.status === "READY_FOR_PRODUCTION"
                      ? "An Admin can start production once the project is ready."
                      : "Stages are created automatically when production starts and will appear here."
                  }
                />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[820px] text-left text-sm">
                    <thead className="bg-slate-50 text-[10px] font-semibold tracking-wide text-slate-500 uppercase">
                      <tr>
                        <th className="px-5 py-3">Stage</th>
                        <th className="px-3 py-3 text-right">Received</th>
                        <th className="px-3 py-3 text-right">Completed</th>
                        <th className="px-3 py-3 text-right">Remaining</th>
                        <th className="px-3 py-3">Progress</th>
                        <th className="px-3 py-3">Status</th>
                        <th className="px-5 py-3 text-right">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {sortedStages.map((stage) => {
                        const stageComplete = stage.is_completed;
                        const stageStarted = stage.quantity_received > 0;
                        const stateLabel = stageComplete
                          ? "Completed"
                          : stageStarted
                            ? "In progress"
                            : "Waiting";
                        const stateClass = stageComplete
                          ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                          : stageStarted
                            ? "border-indigo-200 bg-indigo-50 text-indigo-700"
                            : "border-slate-200 bg-slate-50 text-slate-500";
                        return (
                          <tr key={stage.id} className="align-middle">
                            <td className="px-5 py-3">
                              <p className="font-medium text-slate-900">
                                {PRODUCTION_STAGE_LABELS[stage.stage]}
                              </p>
                              <div className="mt-1 flex flex-wrap items-center gap-1.5">
                                <DepartmentBadge
                                  department={stage.department}
                                />
                              </div>
                            </td>
                            <td className="px-3 py-3 text-right tabular-nums text-slate-700">
                              {stage.quantity_received}
                            </td>
                            <td className="px-3 py-3 text-right tabular-nums font-semibold text-slate-900">
                              {stage.quantity_completed}
                            </td>
                            <td className="px-3 py-3 text-right tabular-nums text-slate-600">
                              {stage.quantity_remaining}
                            </td>
                            <td className="px-3 py-3">
                              <div className="flex min-w-28 items-center gap-2">
                                <ProgressBar
                                  value={stage.progress_percent}
                                  className="flex-1"
                                />
                                <span className="w-12 text-right text-[11px] tabular-nums text-slate-500">
                                  {stage.progress_percent}%
                                </span>
                              </div>
                            </td>
                            <td className="px-3 py-3">
                              <Badge className={stateClass}>{stateLabel}</Badge>
                            </td>
                            <td className="px-5 py-3 text-right">
                              {!stageComplete &&
                              stageStarted &&
                              canLogStageFor(stage) ? (
                                <Button
                                  variant="outline"
                                  size="sm"
                                  onClick={() =>
                                    setStageProgressStage(stage.stage)
                                  }
                                >
                                  <Plus className="h-3.5 w-3.5" />
                                  Log
                                </Button>
                              ) : !stageComplete && stageStarted ? (
                                <span className="text-[10px] text-slate-400">
                                  {PRODUCTION_STAGE_LABELS[stage.stage]} team
                                </span>
                              ) : null}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          ) : null}

          <Card>
            <CardHeader
              title="Progress log"
              description={
                isRnd
                  ? "Append-only history of R&D milestone and progress updates"
                  : "Append-only history of stage quantity updates"
              }
              action={
                isRnd && canLogRndProgress ? (
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => setProgressOpen(true)}
                  >
                    <Plus className="h-3.5 w-3.5" />
                    Log update
                  </Button>
                ) : null
              }
            />
            {progressQuery.isLoading ? (
              <div className="space-y-3 p-5">
                <Skeleton className="h-14" />
                <Skeleton className="h-14" />
              </div>
            ) : progressQuery.isError ? (
              <div className="p-5">
                <AlertBanner tone="danger">
                  {errorMessage(progressQuery.error)}
                </AlertBanner>
              </div>
            ) : !progressQuery.data?.items.length ? (
              <EmptyState
                icon={<History className="h-5 w-5" />}
                title="No progress updates yet"
                description={
                  isRnd
                    ? canLogRndProgress
                      ? "Log milestone or status updates; progress % is optional. 100% is set at Admin sign-off."
                      : "R&D updates logged by the assignee or an Admin will appear here."
                    : "Stage quantity updates logged from the Production stages card will appear here."
                }
              />
            ) : (
              <>
                <div className="p-5">
                  {progressQuery.data.items.map((log, index) => (
                    <div
                      key={log.id}
                      className="relative flex gap-3 pb-5 last:pb-0"
                    >
                      {index < progressQuery.data.items.length - 1 ? (
                        <span className="absolute top-8 bottom-0 left-4 w-px bg-slate-200" />
                      ) : null}
                      <Avatar name={log.user.name} className="relative z-10" />
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div>
                            <p className="text-xs font-semibold text-slate-900">
                              {log.user.name}
                            </p>
                            <p className="text-[10px] text-slate-400">
                              {formatDateTime(log.created_at)}
                            </p>
                          </div>
                          <div className="flex flex-wrap items-center gap-1.5">
                            {log.stage ? (
                              <>
                                <Badge className="border-indigo-200 bg-indigo-50 text-indigo-700">
                                  {PRODUCTION_STAGE_LABELS[log.stage]}
                                </Badge>
                                <Badge className="border-teal-200 bg-teal-50 text-teal-700">
                                  {log.quantity_completed ?? 0}/
                                  {log.quantity_received ?? 0}
                                  {log.progress_percent !== null
                                    ? ` · ${log.progress_percent}%`
                                    : ""}
                                </Badge>
                              </>
                            ) : log.progress_percent !== null ? (
                              <Badge className="border-teal-200 bg-teal-50 text-teal-700">
                                {log.progress_percent}%
                              </Badge>
                            ) : null}
                          </div>
                        </div>
                        <p className="mt-1.5 text-xs leading-5 whitespace-pre-wrap text-slate-600">
                          {log.note}
                        </p>
                      </div>
                    </div>
                  ))}
                </div>
                {progressQuery.data.pages > 1 ? (
                  <div className="flex items-center justify-between border-t border-slate-100 px-5 py-3">
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={progressPage <= 1}
                      onClick={() => setProgressPage((current) => current - 1)}
                    >
                      Previous
                    </Button>
                    <span className="text-[11px] text-slate-500">
                      Page {progressQuery.data.page} of{" "}
                      {progressQuery.data.pages}
                    </span>
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={progressPage >= progressQuery.data.pages}
                      onClick={() => setProgressPage((current) => current + 1)}
                    >
                      Next
                    </Button>
                  </div>
                ) : null}
              </>
            )}
          </Card>

          {/* {canAct ? (
            <Card>
              <CardHeader
                title="Attachments"
                description="Files are stored locally on the server with configured size and type limits."
                action={
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => fileInputRef.current?.click()}
                    loading={upload.isPending}
                  >
                    <Upload className="h-3.5 w-3.5" />
                    Upload file
                  </Button>
                }
              />
              <input
                ref={fileInputRef}
                type="file"
                className="hidden"
                onChange={handleFileChange}
                aria-label="Upload attachment"
              />
              {attachmentsQuery.isLoading ? (
                <div className="space-y-2 p-5">
                  <Skeleton className="h-10" />
                  <Skeleton className="h-10" />
                </div>
              ) : attachmentsQuery.isError ? (
                <div className="p-5">
                  <AlertBanner tone="danger">
                    {errorMessage(attachmentsQuery.error)}
                  </AlertBanner>
                </div>
              ) : !attachmentsQuery.data?.length ? (
                <EmptyState
                  icon={<Paperclip className="h-5 w-5" />}
                  title="No attachments"
                  description="Upload specifications, test evidence, or handover documents."
                />
              ) : (
                <div className="divide-y divide-slate-100">
                  {attachmentsQuery.data.map((attachment) => (
                    <div
                      key={attachment.id}
                      className="flex flex-wrap items-center gap-3 px-5 py-3"
                    >
                      <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-slate-100 text-slate-500">
                        <FileText className="h-4 w-4" />
                      </span>
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-xs font-semibold text-slate-900">
                          {attachment.filename}
                        </p>
                        <p className="text-[10px] text-slate-400">
                          {formatBytes(attachment.size_bytes)} ·{" "}
                          {attachment.uploader.name} ·{" "}
                          {formatDateTime(attachment.created_at)}
                        </p>
                      </div>
                      <a
                        href={apiUrl(attachment.download_url)}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-[11px] font-semibold text-slate-700 shadow-sm hover:bg-slate-50"
                      >
                        <Download className="h-3.5 w-3.5" />
                        Download
                      </a>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          ) : null} */}
        </div>

        <div className="space-y-6">
          <Card>
            <CardHeader
              title="Workflow"
              description={
                isRnd
                  ? project.assignee
                    ? `Milestone tracking · assigned to ${project.assignee.name}`
                    : "Milestone tracking · no assignee"
                  : PROJECT_STATUS_LABELS[project.status]
              }
            />
            <div className="p-5">
              <ol className="space-y-0">
                {flowSteps.map((step, index) => {
                  const active = index === flowIndex;
                  const complete =
                    index < flowIndex || project.status === "COMPLETED";
                  return (
                    <li
                      key={step}
                      className="relative flex gap-3 pb-5 last:pb-0"
                    >
                      {index < flowSteps.length - 1 ? (
                        <span
                          className={cn(
                            "absolute top-6 bottom-0 left-[11px] w-px",
                            complete ? "bg-teal-300" : "bg-slate-200",
                          )}
                        />
                      ) : null}
                      <span
                        className={cn(
                          "relative z-10 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border-2",
                          complete
                            ? "border-teal-500 bg-teal-500 text-white"
                            : active
                              ? "border-[#0f5c73] bg-white text-[#0f5c73] ring-4 ring-teal-50"
                              : "border-slate-300 bg-white text-slate-300",
                        )}
                      >
                        {complete ? (
                          <CheckCircle2 className="h-3.5 w-3.5" />
                        ) : (
                          <Circle className="h-2 w-2 fill-current" />
                        )}
                      </span>
                      <div className="pt-0.5">
                        <p
                          className={cn(
                            "text-xs font-semibold",
                            active
                              ? "text-slate-900"
                              : complete
                                ? "text-slate-700"
                                : "text-slate-400",
                          )}
                        >
                          {PROJECT_STATUS_LABELS[step]}
                        </p>
                        {active && project.status === "AWAITING_DELIVERY" ? (
                          <p className="mt-0.5 text-[10px] font-medium text-orange-600">
                            Paused · awaiting delivery
                          </p>
                        ) : null}
                      </div>
                    </li>
                  );
                })}
              </ol>

              {isRnd && project.status === "IN_PROGRESS" ? (
                <div className="mt-4 rounded-xl border border-violet-100 bg-violet-50/60 p-3">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold text-slate-800">
                      R&D tracking
                    </span>
                    <span className="font-bold text-slate-900">
                      {project.progress_percent > 0
                        ? `${project.progress_percent}%`
                        : "Update-based"}
                    </span>
                  </div>
                  {project.progress_percent > 0 ? (
                    <ProgressBar
                      value={project.progress_percent}
                      className="mt-2"
                    />
                  ) : null}
                  <p className="mt-2 text-[11px] leading-5 text-slate-600">
                    {project.assignee
                      ? `${project.assignee.name} is the assigned person.`
                      : "No assignee is set."}{" "}
                    R&D is tracked through milestone and status updates.
                    Progress percentage is optional; 100% is set at Admin
                    sign-off.
                  </p>
                  {!isAdmin && !isRndAssignee ? (
                    <p className="mt-1 text-[11px] font-medium text-slate-500">
                      Only the assigned person or an Admin can log progress.
                    </p>
                  ) : null}
                </div>
              ) : null}

              {showWorkflowFooter ? (
                <div className="mt-4 space-y-2 border-t border-slate-100 pt-4">
                  {canStartProduction ? (
                    <Button
                      className="w-full"
                      onClick={() => setStartConfirmOpen(true)}
                      loading={startProduction.isPending}
                    >
                      <Play className="h-4 w-4" />
                      Start production
                    </Button>
                  ) : null}
                  {canComplete ? (
                    <Button
                      className="w-full"
                      variant="success"
                      onClick={() => setCompleteOpen(true)}
                    >
                      <ShieldCheck className="h-4 w-4" />
                      Sign off as completed
                    </Button>
                  ) : null}
                  {project.status === "COMPLETED" ? (
                    <div className="flex items-center gap-2 rounded-lg bg-emerald-50 px-3 py-2 text-xs font-semibold text-emerald-800">
                      <CheckCircle2 className="h-4 w-4" />
                      Project completed
                    </div>
                  ) : null}
                  {isProduction &&
                  !isAdmin &&
                  (project.status === "READY_FOR_PRODUCTION" ||
                    (project.status === "PENDING_INVENTORY" &&
                      project.allocated_units > 0)) ? (
                    <p className="text-[11px] leading-5 text-slate-500">
                      An Admin can start production for the allocated units
                      when the team is ready.
                    </p>
                  ) : null}
                  {isProduction &&
                  !isAdmin &&
                  project.status !== "READY_FOR_PRODUCTION" &&
                  !(
                    project.status === "PENDING_INVENTORY" &&
                    project.allocated_units > 0
                  ) ? (
                    <p className="text-[11px] leading-5 text-slate-500">
                      Each department logs its own workflow stage. An Admin
                      signs off the project once Dispatch is complete.
                    </p>
                  ) : null}
                </div>
              ) : null}
            </div>
          </Card>

          <Card>
            <CardHeader
              title="Team"
              description={
                isRnd
                  ? `${project.members.length} assigned · assignee must remain a member`
                  : `${project.members.length} assigned`
              }
              action={
                isAdmin ? (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => setMembersOpen(true)}
                  >
                    Manage
                  </Button>
                ) : null
              }
            />
            <div className="divide-y divide-slate-100">
              {project.members.map((member) => (
                <div
                  key={member.id}
                  className="flex items-center gap-3 px-5 py-3"
                >
                  <Avatar name={member.user.name} />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-xs font-semibold text-slate-900">
                      {member.user.name}
                    </p>
                    <p className="truncate text-[10px] text-slate-400">
                      {member.user.email}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-1.5">
                    {isRnd && project.assignee_id === member.user.id ? (
                      <Badge className="border-violet-200 bg-violet-50 text-violet-700">
                        Assignee
                      </Badge>
                    ) : null}
                    <DepartmentBadge
                      department={member.department}
                      other={member.user.department_other}
                    />
                  </div>
                </div>
              ))}
            </div>
          </Card>

          <Card>
            <CardHeader
              title="Purchase requests"
              description={`${purchasesQuery.data?.total ?? 0} raised for this project`}
              action={
                <Link
                  href="/purchases"
                  className="text-[11px] font-semibold text-[#0f5c73] hover:underline"
                >
                  View all
                </Link>
              }
            />
            {purchasesQuery.isLoading ? (
              <div className="space-y-2 p-5">
                <Skeleton className="h-10" />
                <Skeleton className="h-10" />
              </div>
            ) : !purchasesQuery.data?.items.length ? (
              <EmptyState
                icon={<ShoppingCart className="h-5 w-5" />}
                title="No purchase requests"
                description="Shortages can be raised directly from the BOM line."
              />
            ) : (
              <div className="divide-y divide-slate-100">
                {purchasesQuery.data.items.slice(0, 5).map((request) => {
                  const lines =
                    request.items.length > 0
                      ? request.items
                      : request.item
                        ? [
                            {
                              id: request.item.id,
                              item: request.item,
                              quantity: request.quantity ?? 0,
                            },
                          ]
                        : [];
                  const totalQuantity = lines.reduce(
                    (total, line) => total + line.quantity,
                    0,
                  );
                  const label =
                    lines.length === 1
                      ? lines[0].item.name
                      : lines.length > 1
                        ? `${lines.length} shortage components`
                        : "No items";
                  return (
                    <Link
                      key={request.id}
                      href={`/purchases/${request.id}`}
                      className="flex items-center justify-between gap-3 px-5 py-3 transition hover:bg-slate-50/80"
                    >
                      <span className="min-w-0">
                        <span className="block truncate text-xs font-semibold text-slate-900">
                          {label}
                        </span>
                        <span className="mt-0.5 block text-[10px] text-slate-400">
                          Qty {totalQuantity} · {formatDate(request.created_at)}
                        </span>
                      </span>
                      <span className="flex shrink-0 items-center gap-2">
                        <PurchaseStatusBadge status={request.status} />
                        <ChevronRight className="h-3.5 w-3.5 text-slate-400" />
                      </span>
                    </Link>
                  );
                })}
              </div>
            )}
          </Card>

          <Card>
            <CardHeader title="Project record" />
            <dl className="space-y-2.5 p-5 text-xs">
              <RecordRow label="Created by" value={project.creator.name} />
              <RecordRow
                label="Created"
                value={formatDateTime(project.created_at)}
              />
              <RecordRow
                label="Start date"
                value={formatDate(project.start_date, "Not set")}
              />
              <RecordRow
                label="Deadline"
                value={formatDate(project.end_date, "Not set")}
              />
              <RecordRow
                label="Estimated completion"
                value={formatDate(project.estimated_completion_date, "Not set")}
              />
              {project.estimate_setter &&
              project.estimated_completion_set_at ? (
                <RecordRow
                  label="Estimate updated by"
                  value={`${project.estimate_setter.name} · ${formatDateTime(
                    project.estimated_completion_set_at,
                  )}`}
                />
              ) : null}
              {isProduction ? (
                <>
                  <RecordRow
                    label="Quantity"
                    value={`${project.quantity} units`}
                  />
                  <RecordRow
                    label="Completed quantity"
                    value={`${project.completed_quantity} units`}
                  />
                </>
              ) : (
                <RecordRow
                  label="Assignee"
                  value={project.assignee?.name ?? "Unassigned"}
                />
              )}
              <RecordRow
                label="BOM template"
                value={project.bom?.name ?? "Not attached"}
              />
              <RecordRow
                label="Last status change"
                value={formatDateTime(project.status_changed_at)}
              />
              <RecordRow label="Project ID" value={project.id} mono />
            </dl>
          </Card>
        </div>
      </div>

      {editOpen ? (
        <EditProjectModal
          project={project}
          onClose={() => setEditOpen(false)}
        />
      ) : null}
      {estimateOpen ? (
        <EstimateModal
          project={project}
          isAdmin={isAdmin}
          onClose={() => setEstimateOpen(false)}
        />
      ) : null}
      {membersOpen ? (
        <MembersModal
          project={project}
          users={usersQuery.data ?? []}
          onClose={() => setMembersOpen(false)}
        />
      ) : null}
      {bomOpen ? (
        <BomModal
          project={project}
          inventory={inventoryQuery.data ?? []}
          onClose={() => setBomOpen(false)}
        />
      ) : null}
      {attachBomOpen ? (
        <AttachBomModal
          project={project}
          boms={bomsQuery.data ?? []}
          bomsLoading={bomsQuery.isLoading}
          onClose={() => setAttachBomOpen(false)}
        />
      ) : null}
      {bomDetailsOpen ? (
        <BomDetailsModal
          project={project}
          open={bomDetailsOpen}
          onClose={() => setBomDetailsOpen(false)}
          openRequestsByItem={openRequestsByItem}
          isProduction={isProduction}
          canRequestLine={canAct && project.status !== "COMPLETED"}
          requestingItemId={
            createRequest.isPending ? createRequest.variables?.itemId : undefined
          }
          requestsLoading={purchasesQuery.isLoading}
          onRequestLine={(itemId) => {
            const line = project.bom_lines.find(
              (candidate) => candidate.item.id === itemId,
            );
            setShortageRequest({
              itemId,
              title: "Raise purchase request",
              description: line
                ? `${line.item.sku} · ${line.item.name}`
                : project.name,
            });
          }}
          footer={
            <>
              <Button
                variant="outline"
                onClick={() => setBomDetailsOpen(false)}
              >
                Close
              </Button>
              {isAdmin && canAttachBom ? (
                <Button
                  variant="outline"
                  onClick={() => {
                    setBomDetailsOpen(false);
                    setAttachBomOpen(true);
                  }}
                  disabled={bomsQuery.isLoading}
                >
                  <Layers className="h-3.5 w-3.5" />
                  Attach BOM
                </Button>
              ) : null}
              {isAdmin && canEditBom ? (
                <Button
                  variant="outline"
                  onClick={() => {
                    setBomDetailsOpen(false);
                    setBomOpen(true);
                  }}
                  disabled={inventoryQuery.isLoading}
                  title={
                    isProduction
                      ? "Edit BOM before production starts or a purchase request is raised"
                      : "Edit BOM"
                  }
                >
                  <Pencil className="h-3.5 w-3.5" />
                  Edit BOM
                </Button>
              ) : null}
              {isAdmin && canVerifyBom ? (
                <Button
                  variant="primary"
                  onClick={() => verifyBom.mutate()}
                  loading={verifyBom.isPending}
                  disabled={!hasBomLines || verifyBom.isPending}
                  title={
                    hasBomLines
                      ? "Verify BOM and send to Store for inventory allocation"
                      : "Add BOM lines or attach a template first"
                  }
                >
                  <ShieldCheck className="h-3.5 w-3.5" />
                  Verify BOM
                </Button>
              ) : null}
            </>
          }
        />
      ) : null}
      {progressOpen ? (
        <ProgressModal
          project={project}
          onClose={() => setProgressOpen(false)}
        />
      ) : null}
      {stageRowForModal ? (
        <StageProgressModal
          project={project}
          stageRow={stageRowForModal}
          onClose={() => setStageProgressStage(null)}
        />
      ) : null}
      {completeOpen ? (
        <CompleteProjectModal
          project={project}
          onClose={() => setCompleteOpen(false)}
        />
      ) : null}
      {allocateOpen ? (
        <AllocateStockModal
          project={project}
          onClose={() => setAllocateOpen(false)}
        />
      ) : null}
      {shortageRequest ? (
        <RequestShortageModal
          title={shortageRequest.title}
          description={shortageRequest.description}
          loading={
            shortageRequest.itemId
              ? createRequest.isPending
              : createShortageRequest.isPending
          }
          onClose={() => setShortageRequest(null)}
          onSubmit={(reason) => {
            if (shortageRequest.itemId) {
              createRequest.mutate({
                itemId: shortageRequest.itemId,
                reason,
              });
            } else {
              createShortageRequest.mutate(reason);
            }
          }}
        />
      ) : null}
      <StartProductionModal
        open={startConfirmOpen}
        onClose={() => setStartConfirmOpen(false)}
        onConfirm={() => startProduction.mutate()}
        loading={startProduction.isPending}
        project={project}
      />
    </div>
  );
}

function SummaryCard({
  icon: Icon,
  label,
  value,
  hint,
  tone = "bg-slate-100 text-slate-700",
  children,
}: {
  icon: typeof ClipboardCheck;
  label: string;
  value: string;
  hint: string;
  tone?: string;
  children?: ReactNode;
}) {
  return (
    <Card className="p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-[11px] font-medium text-slate-500">{label}</p>
          <p className="mt-1 truncate text-xl font-bold text-slate-900">
            {value}
          </p>
          <p className="mt-0.5 text-[10px] text-slate-400">{hint}</p>
        </div>
        <span
          className={cn(
            "flex h-9 w-9 items-center justify-center rounded-lg",
            tone,
          )}
        >
          <Icon className="h-4 w-4" />
        </span>
      </div>
      {children}
    </Card>
  );
}

function RecordRow({
  label,
  value,
  mono,
}: {
  label: string;
  value: string;
  mono?: boolean;
}) {
  return (
    <div className="flex items-start justify-between gap-4">
      <dt className="text-slate-500">{label}</dt>
      <dd
        className={cn(
          "max-w-[65%] text-right font-medium text-slate-800",
          mono && "truncate font-mono text-[10px]",
        )}
        title={mono ? value : undefined}
      >
        {value}
      </dd>
    </div>
  );
}

function StartProductionModal({
  open,
  onClose,
  onConfirm,
  loading,
  project,
}: {
  open: boolean;
  onClose: () => void;
  onConfirm: () => void;
  loading: boolean;
  project: Project;
}) {
  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Start production"
      description={project.name}
      size="sm"
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={loading}>
            Cancel
          </Button>
          <Button onClick={onConfirm} loading={loading}>
            <Play className="h-4 w-4" />
            Start production
          </Button>
        </>
      }
    >
      <div className="space-y-3 text-sm leading-6 text-slate-600">
        <p>
          The project will move to <strong>In Production</strong> and create
          quantity-tracked stages: Store, Production, Testing, Quality, and
          Dispatch.
        </p>
        <p className="rounded-lg bg-slate-50 px-3 py-2 text-xs">
          Production starts for the <strong>{project.allocated_units}</strong>{" "}
          allocated unit{project.allocated_units === 1 ? "" : "s"} of{" "}
          <strong>{project.quantity}</strong>. Each department logs its own stage
          quantities; downstream stages receive them automatically and status
          advances until all allocated units are dispatched. Additional stock can
          be allocated later to produce the remaining units.
        </p>
      </div>
    </Modal>
  );
}
