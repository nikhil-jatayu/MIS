"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  ChevronDown,
  PackageCheck,
  Plus,
  ShoppingCart,
  Trash2,
  TriangleAlert,
} from "lucide-react";
import Link from "next/link";
import { useState, type ReactNode } from "react";
import { toast } from "sonner";

import {
  Button,
  Field,
  Input,
  Modal,
  SearchableSelect,
  Select,
  Textarea,
} from "@/components/ui";
import { apiFetch, errorMessage } from "@/lib/api";
import type {
  BOM,
  InventoryItem,
  ProductionStage,
  Project,
  ProjectStage,
  UserSummary,
} from "@/lib/types";
import {
  cn,
  DEPARTMENT_LABELS,
  PRIORITY_LABELS,
  projectBomName,
  PRODUCTION_STAGE_LABELS,
  PROJECT_STATUS_LABELS,
} from "@/lib/utils";

function useRefreshProject(projectId: string) {
  const queryClient = useQueryClient();
  return () => {
    void queryClient.invalidateQueries({ queryKey: ["project", projectId] });
    void queryClient.invalidateQueries({ queryKey: ["projects"] });
    void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
    void queryClient.invalidateQueries({ queryKey: ["purchase-requests"] });
    void queryClient.invalidateQueries({ queryKey: ["progress", projectId] });
    void queryClient.invalidateQueries({ queryKey: ["attachments", projectId] });
    void queryClient.invalidateQueries({ queryKey: ["inventory"] });
  };
}

export function EditProjectModal({
  project,
  onClose,
}: {
  project: Project;
  onClose: () => void;
}) {
  const refresh = useRefreshProject(project.id);
  const [name, setName] = useState(project.name);
  const [description, setDescription] = useState(project.description ?? "");
  const [priority, setPriority] = useState(project.priority);
  const [startDate, setStartDate] = useState(project.start_date ?? "");
  const [endDate, setEndDate] = useState(project.end_date ?? "");
  const [error, setError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: () =>
      apiFetch<Project>(`/projects/${project.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          name,
          description: description || null,
          priority,
          start_date: startDate || null,
          end_date: endDate || null,
        }),
      }),
    onSuccess: () => {
      refresh();
      toast.success("Project updated");
      onClose();
    },
    onError: (mutationError) => {
      setError(errorMessage(mutationError));
      toast.error(errorMessage(mutationError));
    },
  });

  function submit() {
    setError(null);
    if (name.trim().length < 2) {
      setError("Project name must be at least 2 characters.");
      return;
    }
    if (startDate && endDate && endDate < startDate) {
      setError("Deadline must be on or after the start date.");
      return;
    }
    mutation.mutate();
  }

  return (
    <Modal
      open
      onClose={onClose}
      title="Edit project"
      description="Deadline changes are recorded as a distinct audit event."
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={mutation.isPending}>
            Cancel
          </Button>
          <Button onClick={submit} loading={mutation.isPending}>
            Save changes
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <Field label="Project name" htmlFor="edit-project-name" required>
          <Input
            id="edit-project-name"
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
        </Field>
        <Field label="Description" htmlFor="edit-project-description">
          <Textarea
            id="edit-project-description"
            value={description}
            onChange={(event) => setDescription(event.target.value)}
          />
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Priority" htmlFor="edit-project-priority">
            <Select
              id="edit-project-priority"
              value={priority}
              onChange={(event) =>
                setPriority(event.target.value as Project["priority"])
              }
            >
              {Object.entries(PRIORITY_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
          </Field>
          <div />
          <Field label="Start date" htmlFor="edit-project-start">
            <Input
              id="edit-project-start"
              type="date"
              value={startDate}
              onChange={(event) => setStartDate(event.target.value)}
            />
          </Field>
          <Field label="Deadline" htmlFor="edit-project-end">
            <Input
              id="edit-project-end"
              type="date"
              value={endDate}
              onChange={(event) => setEndDate(event.target.value)}
            />
          </Field>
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

export function EstimateModal({
  project,
  isAdmin,
  onClose,
}: {
  project: Project;
  isAdmin: boolean;
  onClose: () => void;
}) {
  const refresh = useRefreshProject(project.id);
  const [estimate, setEstimate] = useState(
    project.estimated_completion_date ?? "",
  );
  const [error, setError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: () =>
      apiFetch<Project>(`/projects/${project.id}/estimate`, {
        method: "PATCH",
        body: JSON.stringify({
          estimated_completion_date: estimate || null,
        }),
      }),
    onSuccess: () => {
      refresh();
      toast.success("Estimated completion date updated");
      onClose();
    },
    onError: (mutationError) => {
      setError(errorMessage(mutationError));
      toast.error(errorMessage(mutationError));
    },
  });

  return (
    <Modal
      open
      onClose={onClose}
      title={project.estimated_completion_date ? "Revise estimate" : "Set estimate"}
      description={
        isAdmin
          ? "Admins can change the estimate at any time; every change is audited."
          : "Team members can set the estimate once. Ask an admin for later revisions."
      }
      size="sm"
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={mutation.isPending}>
            Cancel
          </Button>
          <Button
            onClick={() => {
              if (estimate && project.start_date && estimate < project.start_date) {
                setError("Estimated completion must be on or after the start date.");
                return;
              }
              mutation.mutate();
            }}
            loading={mutation.isPending}
          >
            Save estimate
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <Field
          label="Estimated completion"
          htmlFor="estimate-date"
          hint={
            project.start_date
              ? `Must be on or after the start date (${project.start_date}).`
              : "Planned finish date for this project."
          }
        >
          <Input
            id="estimate-date"
            type="date"
            value={estimate}
            onChange={(event) => setEstimate(event.target.value)}
          />
        </Field>
        {project.estimated_completion_set_at && project.estimate_setter ? (
          <p className="text-xs leading-5 text-slate-500">
            Last updated by {project.estimate_setter.name}.
          </p>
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

export function MembersModal({
  project,
  users,
  onClose,
}: {
  project: Project;
  users: UserSummary[];
  onClose: () => void;
}) {
  const refresh = useRefreshProject(project.id);
  const [rows, setRows] = useState<{ user_id: string }[]>(() => {
    const initial = project.members.map((member) => ({
      user_id: member.user.id,
    }));
    if (
      project.type === "RND" &&
      project.assignee_id &&
      !initial.some((row) => row.user_id === project.assignee_id)
    ) {
      initial.unshift({ user_id: project.assignee_id });
    }
    return initial.length ? initial : [{ user_id: "" }];
  });
  const [error, setError] = useState<string | null>(null);

  const optionMap = new Map<string, UserSummary>();
  for (const person of users) optionMap.set(person.id, person);
  for (const member of project.members) {
    if (!optionMap.has(member.user.id)) optionMap.set(member.user.id, member.user);
  }
  if (project.assignee && !optionMap.has(project.assignee.id)) {
    optionMap.set(project.assignee.id, project.assignee);
  }
  const options = Array.from(optionMap.values());

  const mutation = useMutation({
    mutationFn: () =>
      apiFetch<Project>(`/projects/${project.id}/members`, {
        method: "PUT",
        body: JSON.stringify({ members: rows }),
      }),
    onSuccess: () => {
      refresh();
      toast.success("Project team updated");
      onClose();
    },
    onError: (mutationError) => {
      setError(errorMessage(mutationError));
      toast.error(errorMessage(mutationError));
    },
  });

  function submit() {
    setError(null);
    if (rows.length === 0) {
      setError("Assign at least one person.");
      return;
    }
    if (rows.some((row) => !row.user_id)) {
      setError("Select a person for every row.");
      return;
    }
    if (new Set(rows.map((row) => row.user_id)).size !== rows.length) {
      setError("Each person can only be assigned once.");
      return;
    }
    if (
      project.type === "RND" &&
      project.assignee_id &&
      !rows.some((row) => row.user_id === project.assignee_id)
    ) {
      setError("The assigned R&D person must remain a project member.");
      return;
    }
    mutation.mutate();
  }

  return (
    <Modal
      open
      onClose={onClose}
      title="Manage project team"
      description={
        project.type === "RND"
          ? "Admins can update team members. The assigned R&D person must remain a member."
          : "Admins can update members at any workflow stage."
      }
      size="lg"
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={mutation.isPending}>
            Cancel
          </Button>
          <Button onClick={submit} loading={mutation.isPending}>
            Save team
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        {rows.map((row, index) => {
          const selectedIds = rows.map((item) => item.user_id);
          const isAssigneeRow =
            project.type === "RND" && row.user_id === project.assignee_id;
          const selectedPerson = options.find(
            (candidate) => candidate.id === row.user_id,
          );
          const fixedDepartment = selectedPerson?.department ?? null;
          return (
            <div
              key={index}
              className="grid gap-3 rounded-xl border border-slate-200 bg-slate-50/50 p-3 sm:grid-cols-[1fr_180px_36px]"
            >
              <Field
                label={isAssigneeRow ? "Person · assignee locked" : "Person"}
                htmlFor={`member-existing-${index}`}
              >
                <Select
                  id={`member-existing-${index}`}
                  value={row.user_id}
                  disabled={isAssigneeRow}
                  onChange={(event) => {
                    const userId = event.target.value;
                    setRows((current) =>
                      current.map((item, itemIndex) =>
                        itemIndex === index
                          ? { ...item, user_id: userId }
                          : item,
                      ),
                    );
                  }}
                >
                  <option value="">Select a person</option>
                  {options.map((person) => (
                    <option
                      key={person.id}
                      value={person.id}
                      disabled={
                        selectedIds.includes(person.id) &&
                        selectedIds.indexOf(person.id) !== index
                      }
                    >
                      {person.name} · {person.email}
                    </option>
                  ))}
                </Select>
              </Field>
              <div>
                <p className="text-xs font-medium text-slate-700">Department</p>
                <p className="mt-2 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-600">
                  {fixedDepartment
                    ? DEPARTMENT_LABELS[fixedDepartment]
                    : "From user profile"}
                </p>
              </div>
              <div className="flex items-end">
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={() => setRows((current) => current.filter((_, i) => i !== index))}
                  disabled={rows.length === 1 || isAssigneeRow}
                  title={
                    isAssigneeRow
                      ? "The assigned R&D person must remain a project member"
                      : "Remove member"
                  }
                >
                  <Trash2 className="h-4 w-4 text-red-500" />
                </Button>
              </div>
            </div>
          );
        })}
        <Button
          variant="outline"
          size="sm"
          onClick={() =>
            setRows((current) => [...current, { user_id: "" }])
          }
        >
          <Plus className="h-3.5 w-3.5" />
          Add member
        </Button>
        {error ? (
          <p className="rounded-lg bg-red-50 px-3 py-2 text-xs font-medium text-red-700">
            {error}
          </p>
        ) : null}
      </div>
    </Modal>
  );
}

export function BomModal({
  project,
  inventory,
  onClose,
}: {
  project: Project;
  inventory: InventoryItem[];
  onClose: () => void;
}) {
  const refresh = useRefreshProject(project.id);
  const [rows, setRows] = useState(
    project.bom_lines.map((line) => ({
      item_id: line.item.id,
      quantity_required: line.quantity_required,
    })),
  );
  const [error, setError] = useState<string | null>(null);
  const inventoryMap = new Map(inventory.map((item) => [item.id, item]));
  const isProduction = project.type === "PRODUCTION";

  const mutation = useMutation({
    mutationFn: () =>
      apiFetch<Project>(`/projects/${project.id}/bom`, {
        method: "PUT",
        body: JSON.stringify({ lines: rows }),
      }),
    onSuccess: (updated) => {
      refresh();
      if (isProduction && updated.status === "BOM_PREPARATION") {
        toast.success("BOM saved. Project moved to BOM preparation.");
      } else if (isProduction && updated.status === "PENDING_INVENTORY") {
        toast.success("BOM saved and sent to Store for inventory allocation.");
      } else {
        toast.success("Bill of materials updated and inventory re-checked");
      }
      onClose();
    },
    onError: (mutationError) => {
      setError(errorMessage(mutationError));
      toast.error(errorMessage(mutationError));
    },
  });

  function submit() {
    setError(null);
    if (rows.some((row) => !row.item_id)) {
      setError("Select an inventory item for every row.");
      return;
    }
    if (rows.some((row) => !Number.isInteger(row.quantity_required) || row.quantity_required < 1)) {
      setError("Every quantity must be a whole number of at least 1.");
      return;
    }
    if (new Set(rows.map((row) => row.item_id)).size !== rows.length) {
      setError("Each inventory item can only appear once.");
      return;
    }
    mutation.mutate();
  }

  return (
    <Modal
      open
      onClose={onClose}
      title={`Edit ${projectBomName(project)}`}
      description={
        isProduction
          ? "Saving releases previous allocations and sends the project to Store / Pending Inventory for stock allocation."
          : "Saving releases previous allocations and best-effort re-allocates stock. R&D stays in progress until sign-off."
      }
      size="lg"
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={mutation.isPending}>
            Cancel
          </Button>
          <Button onClick={submit} loading={mutation.isPending}>
            Save BOM
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        {rows.length === 0 ? (
          <p className="rounded-xl border border-dashed border-slate-300 bg-slate-50 px-4 py-6 text-center text-xs text-slate-500">
            {isProduction
              ? "No BOM lines. Saving will move the project to BOM preparation."
              : "No material lines. Saving clears the R&D BOM requirements."}
          </p>
        ) : null}
        {rows.map((row, index) => {
          const selected = inventoryMap.get(row.item_id);
          const selectedIds = rows.map((item) => item.item_id);
          return (
            <div
              key={index}
              className="rounded-xl border border-slate-200 bg-slate-50/50 p-3"
            >
              <div className="grid gap-3 sm:grid-cols-[1fr_120px_36px]">
                <Field label="Inventory item" htmlFor={`bom-edit-item-${index}`}>
                  <SearchableSelect
                    id={`bom-edit-item-${index}`}
                    value={row.item_id}
                    onChange={(value) =>
                      setRows((current) =>
                        current.map((item, itemIndex) =>
                          itemIndex === index
                            ? { ...item, item_id: value }
                            : item,
                        ),
                      )
                    }
                    placeholder="Select an item"
                    searchPlaceholder="Search by item name or SKU"
                    emptyMessage="No inventory items match your search"
                    options={inventory.map((item) => ({
                      value: item.id,
                      label: `${item.sku} · ${item.name} (${item.quantity_available} available)`,
                      disabled:
                        selectedIds.includes(item.id) &&
                        selectedIds.indexOf(item.id) !== index,
                    }))}
                  />
                </Field>
                <Field label="Quantity" htmlFor={`bom-edit-qty-${index}`}>
                  <Input
                    id={`bom-edit-qty-${index}`}
                    type="number"
                    min={1}
                    step={1}
                    value={row.quantity_required}
                    onChange={(event) =>
                      setRows((current) =>
                        current.map((item, itemIndex) =>
                          itemIndex === index
                            ? {
                                ...item,
                                quantity_required: Number(event.target.value),
                              }
                            : item,
                        ),
                      )
                    }
                  />
                </Field>
                <div className="flex items-end">
                  <Button
                    variant="ghost"
                    size="icon"
                    onClick={() => setRows((current) => current.filter((_, i) => i !== index))}
                    title="Remove item"
                  >
                    <Trash2 className="h-4 w-4 text-red-500" />
                  </Button>
                </div>
              </div>
              {selected ? (
                <p className="mt-2 text-[11px] text-slate-500">
                  Available: <strong>{selected.quantity_available}</strong> units
                  {row.quantity_required > selected.quantity_available ? (
                    <span className="ml-2 font-semibold text-amber-700">
                      Shortage of {row.quantity_required - selected.quantity_available}
                    </span>
                  ) : null}
                </p>
              ) : null}
            </div>
          );
        })}
        <Button
          variant="outline"
          size="sm"
          onClick={() =>
            setRows((current) => [...current, { item_id: "", quantity_required: 1 }])
          }
        >
          <Plus className="h-3.5 w-3.5" />
          Add item
        </Button>
        {error ? (
          <p className="rounded-lg bg-red-50 px-3 py-2 text-xs font-medium text-red-700">
            {error}
          </p>
        ) : null}
      </div>
    </Modal>
  );
}

export function ProgressModal({
  project,
  onClose,
}: {
  project: Project;
  onClose: () => void;
}) {
  const refresh = useRefreshProject(project.id);
  const [percent, setPercent] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: (progressPercent: number | null) =>
      apiFetch(`/projects/${project.id}/progress-logs`, {
        method: "POST",
        body: JSON.stringify({ note, progress_percent: progressPercent }),
      }),
    onSuccess: () => {
      refresh();
      toast.success("R&D update logged");
      onClose();
    },
    onError: (mutationError) => {
      setError(errorMessage(mutationError));
      toast.error(errorMessage(mutationError));
    },
  });

  function submit() {
    setError(null);
    if (note.trim().length < 3) {
      setError("Add a note of at least 3 characters.");
      return;
    }
    const trimmedPercent = percent.trim();
    let progressPercent: number | null = null;
    if (trimmedPercent !== "") {
      progressPercent = Number(trimmedPercent);
      if (!Number.isInteger(progressPercent) || progressPercent < 0) {
        setError("Enter a whole percentage of 0 or higher, or leave it blank.");
        return;
      }
      if (progressPercent < project.progress_percent) {
        setError(`Progress cannot be below the current ${project.progress_percent}%.`);
        return;
      }
      if (progressPercent >= 100) {
        setError("100% is set only at Admin sign-off.");
        return;
      }
    }
    mutation.mutate(progressPercent);
  }

  return (
    <Modal
      open
      onClose={onClose}
      title="Log R&D update"
      description="Record a milestone or status update. Progress percentage is optional and notes are append-only."
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={mutation.isPending}>
            Cancel
          </Button>
          <Button onClick={submit} loading={mutation.isPending}>
            Save update
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
          <div className="flex items-center justify-between text-xs">
            <span className="text-slate-500">Current tracked estimate</span>
            <span className="font-bold text-slate-900">
              {project.progress_percent > 0 ? `${project.progress_percent}%` : "Not set"}
            </span>
          </div>
        </div>
        <Field label="Progress note" htmlFor="progress-note" required>
          <Textarea
            id="progress-note"
            value={note}
            onChange={(event) => setNote(event.target.value)}
            placeholder="What milestone was completed or what is the current status?"
          />
        </Field>
        <Field
          label="Progress estimate (%)"
          htmlFor="progress-percent"
          hint="Optional. Leave blank for a milestone-only update. If entered, it must be at least the current estimate and below 100%."
        >
          <Input
            id="progress-percent"
            type="number"
            min={project.progress_percent}
            max={99}
            step={1}
            value={percent}
            placeholder="Optional"
            onChange={(event) => setPercent(event.target.value)}
          />
        </Field>
        {error ? (
          <p className="rounded-lg bg-red-50 px-3 py-2 text-xs font-medium text-red-700">
            {error}
          </p>
        ) : null}
      </div>
    </Modal>
  );
}

export function CompleteProjectModal({
  project,
  onClose,
}: {
  project: Project;
  onClose: () => void;
}) {
  const refresh = useRefreshProject(project.id);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: () =>
      apiFetch<Project>(`/projects/${project.id}/complete`, {
        method: "POST",
        body: JSON.stringify({ note: note || null }),
      }),
    onSuccess: () => {
      refresh();
      toast.success("Project signed off as completed");
      onClose();
    },
    onError: (mutationError) => {
      setError(errorMessage(mutationError));
      toast.error(errorMessage(mutationError));
    },
  });

  const isRnd = project.type === "RND";
  return (
    <Modal
      open
      onClose={onClose}
      title={isRnd ? "Sign off R&D project" : "Sign off production project"}
      description={
        isRnd
          ? "The R&D project will be marked Completed and signed off at 100%."
          : "The production project will be marked Completed and progress set to 100%."
      }
      size="sm"
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={mutation.isPending}>
            Cancel
          </Button>
          <Button variant="success" onClick={() => mutation.mutate()} loading={mutation.isPending}>
            Complete project
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs leading-5 text-emerald-800">
          <p className="font-semibold">
            {isRnd
              ? `${project.name} is ready for Admin sign-off.`
              : `${project.name} is ready for final sign-off.`}
          </p>
          <p className="mt-0.5">
            {isRnd
              ? `Current manual progress is ${project.progress_percent}%. Sign-off sets progress to 100% and closes the project.`
              : project.stages.length > 0
                ? "All production stages are complete. Sign-off closes the project and makes it read-only."
                : "Production and testing checks are complete. Sign-off closes the project and makes it read-only."}
          </p>
        </div>
        <Field label="Sign-off note (optional)" htmlFor="signoff-note">
          <Textarea
            id="signoff-note"
            value={note}
            onChange={(event) => setNote(event.target.value)}
            placeholder={
              isRnd
                ? "Outcome summary, handover notes, or follow-up references."
                : "Final acceptance notes, handover reference, etc."
            }
          />
        </Field>
        {error ? (
          <p className="rounded-lg bg-red-50 px-3 py-2 text-xs font-medium text-red-700">
            {error}
          </p>
        ) : null}
      </div>
    </Modal>
  );
}

export function AttachBomModal({
  project,
  boms,
  bomsLoading = false,
  onClose,
}: {
  project: Project;
  boms: BOM[];
  bomsLoading?: boolean;
  onClose: () => void;
}) {
  const refresh = useRefreshProject(project.id);
  const isProduction = project.type === "PRODUCTION";
  const [bomId, setBomId] = useState("");
  const [detailsExpanded, setDetailsExpanded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const selectableBoms = boms.filter((bom) => bom.components.length > 0);
  const selectedBom = selectableBoms.find((bom) => bom.id === bomId) ?? null;
  const projectQuantity = project.quantity || 1;
  const templateTotalRequired =
    selectedBom?.components.reduce(
      (total, component) => total + component.quantity_per_unit * projectQuantity,
      0,
    ) ?? 0;
  const existingItemIds = new Set(project.bom_lines.map((line) => line.item.id));
  const duplicateComponents =
    selectedBom && !isProduction
      ? selectedBom.components.filter((component) =>
          existingItemIds.has(component.item.id),
        )
      : [];

  const mutation = useMutation({
    mutationFn: () =>
      apiFetch<Project>(`/projects/${project.id}/bom/attach`, {
        method: "POST",
        body: JSON.stringify({ bom_id: bomId }),
      }),
    onSuccess: (updated) => {
      refresh();
      if (isProduction) {
        if (updated.status === "PENDING_INVENTORY") {
          toast.success("BOM attached and sent to Store for inventory allocation.");
        } else {
          toast.success("BOM template attached");
        }
      } else {
        toast.success("BOM template attached to R&D project");
      }
      onClose();
    },
    onError: (mutationError) => {
      setError(errorMessage(mutationError));
      toast.error(errorMessage(mutationError));
    },
  });

  function submit() {
    setError(null);
    if (!selectedBom) {
      setError("Select a BOM template.");
      return;
    }
    if (selectedBom.components.length === 0) {
      setError("The selected BOM template has no components.");
      return;
    }
    if (duplicateComponents.length > 0) {
      setError(
        `The template contains items already on this project: ${duplicateComponents
          .map((component) => component.item.sku)
          .join(", ")}.`,
      );
      return;
    }
    mutation.mutate();
  }

  return (
    <Modal
      open
      onClose={onClose}
      title="Attach BOM template"
      description={
        isProduction
          ? "Select a reusable BOM template. Required quantities are multiplied by the project quantity."
          : "Select a template to add components to this R&D project. Existing direct lines are kept."
      }
      size="lg"
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={mutation.isPending}>
            Cancel
          </Button>
          <Button
            onClick={submit}
            loading={mutation.isPending}
            disabled={mutation.isPending || bomsLoading || selectableBoms.length === 0}
          >
            Attach BOM
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {bomsLoading ? (
          <p className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-6 text-center text-xs text-slate-500">
            Loading BOM templates…
          </p>
        ) : selectableBoms.length === 0 ? (
          <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50 px-4 py-6 text-center text-xs text-slate-500">
            <p>No BOM templates with components are available.</p>
            <Link
              href="/boms"
              onClick={onClose}
              className="mt-2 inline-block font-semibold text-[#0f5c73] hover:underline"
            >
              Manage BOM templates
            </Link>
          </div>
        ) : (
          <>
            <Field
              label="BOM template"
              htmlFor="attach-bom-select"
              hint={
                isProduction
                  ? `Required quantity = component quantity per unit × ${projectQuantity} project unit(s).`
                  : `Template quantities are multiplied by ${projectQuantity} unit(s).`
              }
              required
            >
              <Select
                id="attach-bom-select"
                value={bomId}
                onChange={(event) => {
                  setBomId(event.target.value);
                  setDetailsExpanded(false);
                  setError(null);
                }}
              >
                <option value="">Select a BOM template</option>
                {selectableBoms.map((bom) => (
                  <option key={bom.id} value={bom.id}>
                    {bom.name} · {bom.components.length} component(s)
                  </option>
                ))}
              </Select>
            </Field>

            {selectedBom ? (
              <div className="space-y-3">
                {selectedBom.description ? (
                  <p className="text-xs leading-5 text-slate-500">
                    {selectedBom.description}
                  </p>
                ) : null}
                <div className="rounded-xl border border-slate-200 bg-slate-50/60 p-3">
                  <button
                    type="button"
                    onClick={() => setDetailsExpanded((current) => !current)}
                    className="flex w-full items-center justify-between gap-3 text-left"
                    aria-expanded={detailsExpanded}
                  >
                    <span className="min-w-0">
                      <span className="block text-xs font-semibold text-slate-900">
                        {selectedBom.name}
                      </span>
                      <span className="mt-0.5 block text-[11px] text-slate-500">
                        {selectedBom.components.length} component
                        {selectedBom.components.length === 1 ? "" : "s"} ·{" "}
                        {templateTotalRequired} qty required for {projectQuantity} unit
                        {projectQuantity === 1 ? "" : "s"} · click to view details
                      </span>
                    </span>
                    <ChevronDown
                      className={cn(
                        "h-4 w-4 shrink-0 text-slate-400 transition",
                        detailsExpanded && "rotate-180",
                      )}
                    />
                  </button>
                  {detailsExpanded ? (
                    <div className="mt-3 overflow-hidden rounded-xl border border-slate-200 bg-white">
                      <div className="max-h-64 overflow-auto">
                        <table className="w-full text-left text-xs">
                        <thead className="bg-slate-50 text-[10px] font-semibold tracking-wide text-slate-500 uppercase">
                          <tr>
                            <th className="px-3 py-2">Component</th>
                            <th className="px-3 py-2 text-right">Per unit</th>
                            <th className="px-3 py-2 text-right">
                              Required ({projectQuantity} unit
                              {projectQuantity === 1 ? "" : "s"})
                            </th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100">
                          {selectedBom.components.map((component) => (
                            <tr key={component.id}>
                              <td className="px-3 py-2">
                                <p className="font-medium text-slate-900">
                                  {component.item.name}
                                </p>
                                <p className="mt-0.5 font-mono text-[10px] text-slate-500">
                                  {component.item.sku} · {component.item.quantity_available} in stock
                                </p>
                              </td>
                              <td className="px-3 py-2 text-right tabular-nums text-slate-600">
                                {component.quantity_per_unit}
                              </td>
                              <td className="px-3 py-2 text-right font-semibold tabular-nums text-slate-900">
                                {component.quantity_per_unit * projectQuantity}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                      </div>
                    </div>
                  ) : null}
                </div>
                <p className="rounded-lg bg-slate-50 px-3 py-2 text-xs leading-5 font-medium text-slate-600">
                  {isProduction
                    ? project.bom_lines.length > 0
                      ? `Attaching this template replaces the ${project.bom_lines.length} existing project BOM line(s) and sends the project to Store / Pending Inventory for allocation.`
                      : "Attaching this template sets it as the project BOM and sends the project to Store / Pending Inventory for allocation."
                    : "Attaching adds these components to existing R&D lines and best-effort allocates stock. R&D stays In Progress."}
                </p>
                {duplicateComponents.length > 0 ? (
                  <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs font-medium text-amber-800">
                    This template contains items already on the project:{" "}
                    {duplicateComponents.map((component) => component.item.sku).join(", ")}.
                    Attaching is disabled until the duplicate lines are resolved.
                  </p>
                ) : null}
              </div>
            ) : null}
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

export function BomDetailsModal({
  project,
  open,
  onClose,
  openRequestsByItem,
  isProduction,
  canRequestLine,
  requestingItemId,
  requestsLoading,
  onRequestLine,
  footer,
}: {
  project: Project;
  open: boolean;
  onClose: () => void;
  openRequestsByItem: Map<string, number>;
  isProduction: boolean;
  canRequestLine: boolean;
  requestingItemId?: string;
  requestsLoading: boolean;
  onRequestLine: (itemId: string) => void;
  footer: ReactNode;
}) {
  const allocatedLines = project.bom_lines.filter(
    (line) => line.quantity_allocated > 0,
  );
  const shortageLines = project.bom_lines.filter(
    (line) => line.quantity_shortage > 0,
  );
  const coveredCount = project.bom_lines.filter(
    (line) => line.quantity_allocated >= line.quantity_required,
  ).length;

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="BOM components"
      description={`${projectBomName(project)} · ${project.bom_lines.length} component${project.bom_lines.length === 1 ? "" : "s"} · ${coveredCount} fully covered`}
      size="xl"
      footer={footer}
    >
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-slate-50/60 p-3">
          <p className="flex items-center gap-1.5 text-[11px] font-semibold tracking-wide text-slate-500 uppercase">
            <PackageCheck className="h-3.5 w-3.5" />
            Available stock allocated
          </p>
          {allocatedLines.length === 0 ? (
            <p className="mt-2 text-xs text-slate-500">
              No stock allocated yet.
            </p>
          ) : (
            <div className="mt-2 max-h-80 space-y-2 overflow-y-auto pr-1">
              {allocatedLines.map((line) => {
                const completion = line.quantity_required
                  ? (line.quantity_allocated / line.quantity_required) * 100
                  : 0;
                return (
                  <div
                    key={line.id}
                    className="rounded-lg border border-slate-100 bg-white px-3 py-2"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p className="truncate text-xs font-semibold text-slate-900">
                          {line.item.name}
                        </p>
                        <p className="mt-0.5 font-mono text-[10px] text-slate-500">
                          {line.item.sku} · {line.item.quantity_available} free in
                          stock
                        </p>
                      </div>
                      <span className="shrink-0 text-[11px] font-semibold text-emerald-700">
                        {line.quantity_allocated} / {line.quantity_required}
                      </span>
                    </div>
                    <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-slate-100">
                      <div
                        className="h-full rounded-full bg-emerald-500"
                        style={{ width: `${Math.min(completion, 100)}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        <div className="rounded-xl border border-amber-200 bg-amber-50/40 p-3">
          <p className="flex items-center gap-1.5 text-[11px] font-semibold tracking-wide text-amber-800 uppercase">
            <TriangleAlert className="h-3.5 w-3.5" />
            Shortage components
          </p>
          {shortageLines.length === 0 ? (
            <p className="mt-2 flex items-center gap-1.5 text-xs font-medium text-emerald-700">
              <CheckCircle2 className="h-3.5 w-3.5" />
              No shortages — all components are covered.
            </p>
          ) : (
            <div className="mt-2 max-h-80 space-y-2 overflow-y-auto pr-1">
              {shortageLines.map((line) => {
                const openQty = openRequestsByItem.get(line.item.id) ?? 0;
                const unrequestedShortage = Math.max(
                  line.quantity_required -
                    line.quantity_allocated -
                    line.item.quantity_available -
                    openQty,
                  0,
                );
                const remaining = Math.max(line.quantity_shortage - openQty, 0);
                return (
                  <div
                    key={line.id}
                    className="rounded-lg border border-amber-100 bg-white px-3 py-2"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p className="truncate text-xs font-semibold text-slate-900">
                          {line.item.name}
                        </p>
                        <p className="mt-0.5 font-mono text-[10px] text-slate-500">
                          {line.item.sku} · {line.item.quantity_available} free in
                          stock
                        </p>
                      </div>
                      <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-amber-50 px-2 py-0.5 text-[11px] font-bold text-amber-700">
                        {unrequestedShortage > 0 ? (
                          <>
                            <TriangleAlert className="h-3 w-3" />
                            {unrequestedShortage} short
                          </>
                        ) : (
                          <>
                            <CheckCircle2 className="h-3 w-3 text-emerald-700" />
                            {openQty > 0 ? "Requested" : "Covered by stock"}
                          </>
                        )}
                      </span>
                    </div>
                    <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2">
                      <p className="text-[11px] text-slate-500">
                        Required {line.quantity_required} · Allocated{" "}
                        {line.quantity_allocated}
                        {openQty > 0 ? (
                          <>
                            {" · "}
                            <span className="font-semibold text-slate-700">
                              {openQty} requested
                            </span>
                          </>
                        ) : null}
                      </p>
                      {remaining > 0 && !isProduction ? (
                        canRequestLine ? (
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => onRequestLine(line.item.id)}
                            loading={requestingItemId === line.item.id}
                            disabled={requestsLoading}
                          >
                            <ShoppingCart className="h-3.5 w-3.5" />
                            Request {remaining}
                          </Button>
                        ) : (
                          <span className="text-[10px] text-slate-400">
                            {project.status === "COMPLETED"
                              ? "Project closed"
                              : "Assigned team only"}
                          </span>
                        )
                      ) : null}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </Modal>
  );
}

export function AllocateStockModal({
  project,
  onClose,
}: {
  project: Project;
  onClose: () => void;
}) {
  const refresh = useRefreshProject(project.id);
  const maxUnits = Math.min(project.max_producible_quantity, project.quantity);
  const lineLimits = new Map(
    project.bom_lines.map((line) => [
      line.id,
      Math.max(
        0,
        Math.min(
          line.item.quantity_available,
          line.quantity_required - line.quantity_allocated,
        ),
      ),
    ]),
  );

  function maximumQuantities(): Record<string, number> {
    const result: Record<string, number> = {};
    for (const line of project.bom_lines) {
      const limit = lineLimits.get(line.id) ?? 0;
      const requiredForMax =
        project.quantity > 0
          ? Math.floor((line.quantity_required * maxUnits) / project.quantity)
          : 0;
      result[line.id] = Math.max(
        0,
        Math.min(limit, requiredForMax - line.quantity_allocated),
      );
    }
    return result;
  }

  const [quantities, setQuantities] = useState<Record<string, number>>(
    maximumQuantities,
  );
  const [error, setError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: (lines: { item_id: string; quantity: number }[]) =>
      apiFetch<Project>(`/projects/${project.id}/allocate-inventory`, {
        method: "POST",
        body: JSON.stringify({ lines }),
      }),
    onSuccess: (updated) => {
      refresh();
      if (updated.status === "READY_FOR_PRODUCTION") {
        toast.success(
          `Allocated stock for ${updated.allocated_units} of ${updated.quantity} units. Project is ready for production.`,
        );
      } else if (updated.allocated_units > project.allocated_units) {
        toast.success(
          `Allocated stock for ${updated.allocated_units} of ${updated.quantity} units. Remaining shortages stay pending.`,
        );
      } else {
        toast.success("Stock allocation saved.");
      }
      onClose();
    },
    onError: (mutationError) => {
      setError(errorMessage(mutationError));
      toast.error(errorMessage(mutationError));
    },
  });

  function submit() {
    setError(null);
    const lines: { item_id: string; quantity: number }[] = [];
    for (const line of project.bom_lines) {
      const quantity = Number(quantities[line.id] ?? 0);
      const limit = lineLimits.get(line.id) ?? 0;
      if (!Number.isInteger(quantity) || quantity < 0) {
        setError(`${line.item.sku}: enter a whole number of units.`);
        return;
      }
      if (quantity > limit) {
        setError(
          `${line.item.sku}: maximum allocatable quantity is ${limit} (remaining requirement and free stock).`,
        );
        return;
      }
      if (quantity > 0) {
        lines.push({ item_id: line.item.id, quantity });
      }
    }
    if (lines.length === 0) {
      setError("Enter at least one component quantity to allocate.");
      return;
    }
    mutation.mutate(lines);
  }

  return (
    <Modal
      open
      onClose={onClose}
      title="Allocate inventory"
      description={project.name}
      size="md"
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={mutation.isPending}>
            Cancel
          </Button>
          <Button onClick={submit} loading={mutation.isPending}>
            <PackageCheck className="h-4 w-4" />
            Allocate selected stock
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <div className="grid grid-cols-3 gap-2 text-center">
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <p className="text-[10px] text-slate-500">Project quantity</p>
            <p className="text-lg font-bold text-slate-900">{project.quantity}</p>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <p className="text-[10px] text-slate-500">Allocated units</p>
            <p className="text-lg font-bold text-slate-900">
              {project.allocated_units}
            </p>
          </div>
          <div className="rounded-lg border border-sky-200 bg-sky-50 p-3">
            <p className="text-[10px] text-sky-700">Max producible</p>
            <p className="text-lg font-bold text-sky-800">{maxUnits}</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600">
          <span>
            Quantities are prefilled for the maximum units the limiting component
            supports. Adjust any line to allocate a smaller partial batch.
          </span>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => {
              setQuantities(maximumQuantities());
              setError(null);
            }}
          >
            Use maximum
          </Button>
        </div>
        <div className="max-h-72 space-y-3 overflow-y-auto pr-1">
          {project.bom_lines.map((line) => {
            const limit = lineLimits.get(line.id) ?? 0;
            const remaining = Math.max(
              line.quantity_required - line.quantity_allocated,
              0,
            );
            return (
              <div
                key={line.id}
                className="rounded-lg border border-slate-200 p-3"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="truncate text-xs font-semibold text-slate-900">
                      {line.item.sku} · {line.item.name}
                    </p>
                    <p className="mt-0.5 text-[10px] text-slate-500">
                      Remaining requirement {remaining} · Free stock{" "}
                      {line.item.quantity_available}
                    </p>
                  </div>
                  <span className="text-[10px] font-semibold text-slate-500">
                    Max {limit}
                  </span>
                </div>
                <Input
                  className="mt-2"
                  type="number"
                  min={0}
                  max={limit}
                  step={1}
                  value={quantities[line.id] ?? 0}
                  onChange={(event) => {
                    const value = Number(event.target.value);
                    setQuantities((current) => ({
                      ...current,
                      [line.id]: Number.isNaN(value) ? 0 : value,
                    }));
                  }}
                />
              </div>
            );
          })}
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

export function RequestShortageModal({
  title,
  description,
  loading,
  onClose,
  onSubmit,
}: {
  title: string;
  description: string;
  loading: boolean;
  onClose: () => void;
  onSubmit: (reason: string) => void;
}) {
  const [reason, setReason] = useState("");

  return (
    <Modal
      open
      onClose={onClose}
      title={title}
      description={description}
      size="sm"
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={loading}>
            Cancel
          </Button>
          <Button onClick={() => onSubmit(reason)} loading={loading}>
            <ShoppingCart className="h-4 w-4" />
            Raise request
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <p className="text-sm leading-6 text-slate-600">
          The request will cover the remaining unrequested shortage and can then
          be reviewed by an Admin.
        </p>
        <Field
          label="Request reason (optional)"
          htmlFor="request-reason"
          hint="Recorded on the purchase request for procurement review."
        >
          <Textarea
            id="request-reason"
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            placeholder="e.g. Production batch requires additional components"
            maxLength={2000}
          />
        </Field>
      </div>
    </Modal>
  );
}

export function StageProgressModal({
  project,
  stageRow,
  onClose,
}: {
  project: Project;
  stageRow: ProjectStage;
  onClose: () => void;
}) {
  const refresh = useRefreshProject(project.id);
  const [quantityCompleted, setQuantityCompleted] = useState(
    stageRow.quantity_completed,
  );
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const stage: ProductionStage = stageRow.stage;
  const remaining = stageRow.quantity_received - stageRow.quantity_completed;

  const mutation = useMutation({
    mutationFn: () =>
      apiFetch<Project>(`/projects/${project.id}/stage-progress`, {
        method: "POST",
        body: JSON.stringify({
          stage,
          quantity_completed: quantityCompleted,
          note: note.trim() || null,
        }),
      }),
    onSuccess: (updated) => {
      refresh();
      if (updated.status === "COMPLETED") {
        toast.success("All stages completed. Project marked Completed.");
      } else if (updated.status !== project.status) {
        toast.success(
          `Stage progress saved. Project moved to ${PROJECT_STATUS_LABELS[updated.status]}.`,
        );
      } else {
        toast.success("Stage progress saved");
      }
      onClose();
    },
    onError: (mutationError) => {
      setError(errorMessage(mutationError));
      toast.error(errorMessage(mutationError));
    },
  });

  function submit() {
    setError(null);
    if (!Number.isInteger(quantityCompleted)) {
      setError("Completed quantity must be a whole number.");
      return;
    }
    if (quantityCompleted < stageRow.quantity_completed) {
      setError(
        `Completed quantity cannot decrease below ${stageRow.quantity_completed}.`,
      );
      return;
    }
    if (quantityCompleted > stageRow.quantity_received) {
      setError(
        `Completed quantity cannot exceed the received quantity of ${stageRow.quantity_received}.`,
      );
      return;
    }
    mutation.mutate();
  }

  return (
    <Modal
      open
      onClose={onClose}
      title={`Log ${PRODUCTION_STAGE_LABELS[stage]} progress`}
      description="Stage quantities flow downstream automatically and update overall production progress."
      size="sm"
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={mutation.isPending}>
            Cancel
          </Button>
          <Button onClick={submit} loading={mutation.isPending}>
            Save stage progress
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
          <div className="flex items-start justify-between gap-2">
            <div>
              <p className="text-sm font-semibold text-slate-900">
                {PRODUCTION_STAGE_LABELS[stage]}
              </p>
              <p className="mt-0.5 text-[10px] text-slate-500">
                {DEPARTMENT_LABELS[stageRow.department]} department
              </p>
            </div>
            <span className="rounded-full bg-white px-2 py-0.5 text-[10px] font-semibold text-slate-600 shadow-sm">
              Stage {stageRow.sequence}
            </span>
          </div>
          <div className="mt-3 grid grid-cols-3 gap-2 text-center">
            <div className="rounded-lg bg-white p-2">
              <p className="text-[10px] text-slate-500">Received</p>
              <p className="text-sm font-bold text-slate-900">
                {stageRow.quantity_received}
              </p>
            </div>
            <div className="rounded-lg bg-white p-2">
              <p className="text-[10px] text-slate-500">Completed</p>
              <p className="text-sm font-bold text-slate-900">
                {stageRow.quantity_completed}
              </p>
            </div>
            <div className="rounded-lg bg-white p-2">
              <p className="text-[10px] text-slate-500">Remaining</p>
              <p className="text-sm font-bold text-slate-900">{remaining}</p>
            </div>
          </div>
        </div>
        <Field
          label="Completed quantity"
          htmlFor="stage-completed-quantity"
          hint={`Between ${stageRow.quantity_completed} and ${stageRow.quantity_received}. Completing this stage passes the quantity to the next stage.`}
          required
        >
          <Input
            id="stage-completed-quantity"
            type="number"
            min={stageRow.quantity_completed}
            max={stageRow.quantity_received}
            step={1}
            value={quantityCompleted}
            onChange={(event) => setQuantityCompleted(Number(event.target.value))}
          />
        </Field>
        <Field label="Progress note (optional)" htmlFor="stage-progress-note">
          <Textarea
            id="stage-progress-note"
            value={note}
            onChange={(event) => setNote(event.target.value)}
            placeholder="What was completed in this stage? Leave blank for an automatic note."
          />
        </Field>
        {error ? (
          <p className="rounded-lg bg-red-50 px-3 py-2 text-xs font-medium text-red-700">
            {error}
          </p>
        ) : null}
      </div>
    </Modal>
  );
}
