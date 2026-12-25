"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Boxes,
  ChevronDown,
  CirclePlus,
  ClipboardCheck,
  Info,
  Layers,
  Plus,
  Trash2,
  UserRound,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { Controller, useFieldArray, useForm, useWatch } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { RequireRole } from "@/components/auth-gate";
import {
  AlertBanner,
  Button,
  Card,
  CardHeader,
  Field,
  Input,
  PageHeader,
  SearchableSelect,
  Select,
  Spinner,
  Textarea,
} from "@/components/ui";
import { apiFetch, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { loadAllBoms, loadAllInventory } from "@/lib/loaders";
import type { Project, UserSummary } from "@/lib/types";
import {
  buttonClass,
  cn,
  PRIORITY_LABELS,
  PROJECT_TYPE_LABELS,
} from "@/lib/utils";

const memberSchema = z.object({
  user_id: z.string(),
});

const componentSchema = z.object({
  item_id: z.string(),
  quantity_required: z.union([z.number(), z.nan()]),
});

function getFirstErrorMessage(value: unknown): string | undefined {
  if (!value || typeof value !== "object") return undefined;
  if (
    "message" in value &&
    typeof (value as { message?: unknown }).message === "string"
  ) {
    return (value as { message: string }).message;
  }
  for (const child of Object.values(value)) {
    const message = getFirstErrorMessage(child);
    if (message) return message;
  }
  return undefined;
}

const projectSchema = z
  .object({
    name: z
      .string()
      .trim()
      .min(2, "Name must be at least 2 characters")
      .max(200),
    description: z.string().max(5000, "Description is too long"),
    type: z.enum(["RND", "PRODUCTION"]),
    priority: z.enum(["LOW", "MEDIUM", "HIGH", "CRITICAL"]),
    start_date: z.string(),
    end_date: z.string(),
    estimated_completion_date: z.string(),
    quantity: z.union([z.number(), z.nan()]),
    assignee_id: z.string(),
    members: z.array(memberSchema),
    bom_id: z.string(),
    components: z.array(componentSchema),
  })
  .superRefine((values, context) => {
    if (
      values.start_date &&
      values.end_date &&
      values.end_date < values.start_date
    ) {
      context.addIssue({
        code: "custom",
        path: ["end_date"],
        message: "Deadline must be on or after the start date",
      });
    }
    if (
      values.start_date &&
      values.estimated_completion_date &&
      values.estimated_completion_date < values.start_date
    ) {
      context.addIssue({
        code: "custom",
        path: ["estimated_completion_date"],
        message: "Estimated completion must be on or after the start date",
      });
    }

    if (
      values.estimated_completion_date &&
      values.end_date &&
      values.estimated_completion_date > values.end_date
    ) {
      context.addIssue({
        code: "custom",
        path: ["estimated_completion_date"],
        message: "Estimated completion date must be on or before the deadline",
      });
    }

    if (values.type === "PRODUCTION") {
      if (
        !Number.isInteger(values.quantity) ||
        values.quantity < 1 ||
        values.quantity > 1_000_000_000
      ) {
        context.addIssue({
          code: "custom",
          path: ["quantity"],
          message:
            Number.isNaN(values.quantity) || values.quantity < 1
              ? "Quantity must be at least 1"
              : "Quantity is too large",
        });
      }
      if (values.members.length === 0) {
        context.addIssue({
          code: "custom",
          path: ["members"],
          message: "Assign at least one person to the project",
        });
      }
      values.members.forEach((member, index) => {
        if (!member.user_id) {
          context.addIssue({
            code: "custom",
            path: ["members", index, "user_id"],
            message: "Select a person",
          });
        }
      });
      const userIds = values.members
        .map((member) => member.user_id)
        .filter(Boolean);
      if (new Set(userIds).size !== userIds.length) {
        context.addIssue({
          code: "custom",
          path: ["members"],
          message: "Each person can only be assigned once",
        });
      }
      return;
    }

    if (!values.assignee_id) {
      context.addIssue({
        code: "custom",
        path: ["assignee_id"],
        message: "Select the assigned person for this R&D project",
      });
    }
    values.components.forEach((line, index) => {
      if (!line.item_id) {
        context.addIssue({
          code: "custom",
          path: ["components", index, "item_id"],
          message: "Select an inventory item",
        });
      }
      if (
        !Number.isInteger(line.quantity_required) ||
        line.quantity_required < 1 ||
        line.quantity_required > 1_000_000
      ) {
        context.addIssue({
          code: "custom",
          path: ["components", index, "quantity_required"],
          message:
            Number.isNaN(line.quantity_required) || line.quantity_required < 1
              ? "Minimum quantity is 1"
              : "Quantity is too large",
        });
      }
    });
    const itemIds = values.components
      .map((line) => line.item_id)
      .filter(Boolean);
    if (new Set(itemIds).size !== itemIds.length) {
      context.addIssue({
        code: "custom",
        path: ["components"],
        message:
          "Each inventory item can only appear once in the direct components",
      });
    }
  });

type ProjectFormValues = z.infer<typeof projectSchema>;

export default function NewProjectPage() {
  return (
    <RequireRole roles={["ADMIN", "SUPER_ADMIN"]}>
      <NewProjectContent />
    </RequireRole>
  );
}

function NewProjectContent() {
  const { user } = useAuth();
  const router = useRouter();
  const queryClient = useQueryClient();

  const peopleQuery = useQuery({
    queryKey: ["users", "options"],
    queryFn: () => apiFetch<UserSummary[]>("/users/options"),
  });
  const inventoryQuery = useQuery({
    queryKey: ["inventory", "all-options"],
    queryFn: loadAllInventory,
  });
  const bomsQuery = useQuery({
    queryKey: ["boms", "all-options"],
    queryFn: loadAllBoms,
  });

  const today = useMemo(() => new Date().toISOString().slice(0, 10), []);

  const {
    register,
    control,
    handleSubmit,
    formState: { errors },
  } = useForm<ProjectFormValues>({
    resolver: zodResolver(projectSchema),
    defaultValues: {
      name: "",
      description: "",
      type: "PRODUCTION",
      priority: "MEDIUM",
      start_date: today,
      end_date: "",
      estimated_completion_date: "",
      quantity: 1,
      assignee_id: "",
      members: [{ user_id: "" }],
      bom_id: "",
      components: [],
    },
  });

  const members = useFieldArray({ control, name: "members" });
  const components = useFieldArray({ control, name: "components" });
  const projectType = useWatch({ control, name: "type" }) ?? "PRODUCTION";
  const bomId = useWatch({ control, name: "bom_id" }) ?? "";
  const watchedMembers = useWatch({ control, name: "members" }) ?? [];
  const watchedComponents = useWatch({ control, name: "components" }) ?? [];
  const inventory = useMemo(
    () => inventoryQuery.data ?? [],
    [inventoryQuery.data],
  );
  const boms = useMemo(() => bomsQuery.data ?? [], [bomsQuery.data]);
  const inventoryMap = useMemo(
    () => new Map(inventory.map((item) => [item.id, item])),
    [inventory],
  );
  const selectedBom = boms.find((bom) => bom.id === bomId) ?? null;
  const [bomPreviewExpanded, setBomPreviewExpanded] = useState(false);

  const createProject = useMutation({
    mutationFn: (values: ProjectFormValues) => {
      const payload: Record<string, unknown> = {
        name: values.name,
        description: values.description || null,
        type: values.type,
        priority: values.priority,
        start_date: values.start_date || null,
        end_date: values.end_date || null,
        estimated_completion_date: values.estimated_completion_date || null,
        bom_id: values.bom_id || null,
      };
      if (values.type === "PRODUCTION") {
        payload.quantity = values.quantity;
        payload.members = values.members.map((member) => ({
          user_id: member.user_id,
        }));
      } else {
        payload.assignee_id = values.assignee_id;
        payload.members = [];
        payload.components = values.components.map((line) => ({
          item_id: line.item_id,
          quantity_required: line.quantity_required,
        }));
      }
      return apiFetch<Project>("/projects", {
        method: "POST",
        body: JSON.stringify(payload),
      });
    },
    onSuccess: (project) => {
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      void queryClient.invalidateQueries({ queryKey: ["inventory"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      if (project.type === "RND") {
        toast.success(
          "R&D project created. The assigned person can log progress.",
        );
      } else if (project.status === "BOM_PREPARATION") {
        toast.success("Project created. Add a BOM during BOM preparation.");
      } else {
        toast.success(
          "Project created and sent to Store for inventory allocation.",
        );
      }
      router.push(`/projects/${project.id}`);
    },
    onError: (error) =>
      toast.error(errorMessage(error, "Unable to create project.")),
  });

  const selectedUserIds = watchedMembers.map((member) => member.user_id);
  const selectedComponentItemIds = watchedComponents.map(
    (line) => line.item_id,
  );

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
        eyebrow="Order intake"
        title="Create project"
        description="Production projects select a reusable BOM template and enter a quantity; R&D projects assign one person and log progress manually."
        actions={
          <span className="rounded-full border border-slate-200 bg-white px-3 py-1 text-[11px] font-medium text-slate-500">
            Created by {user?.name ?? "Admin"}
          </span>
        }
      />

      <form
        onSubmit={handleSubmit(
          (values) => createProject.mutate(values),
          (formErrors) => {
            toast.error(
              getFirstErrorMessage(formErrors) ??
                "Please check the project details and try again.",
            );
          },
        )}
        className="grid gap-6 xl:grid-cols-[1.45fr_1fr]"
        noValidate
      >
        <div className="space-y-6">
          <Card>
            <CardHeader
              title="Project details"
              description="Core information used across dashboards and alerts"
            />
            <div className="space-y-4 p-5">
              <Field
                label="Project name"
                htmlFor="name"
                error={errors.name?.message}
                required
              >
                <Input
                  id="name"
                  placeholder="e.g. Battery management controller — Rev B"
                  {...register("name")}
                />
              </Field>
              <Field
                label="Description"
                htmlFor="description"
                error={errors.description?.message}
                hint="Optional scope, customer context, or delivery notes."
              >
                <Textarea
                  id="description"
                  placeholder="What is being built, and for whom?"
                  {...register("description")}
                />
              </Field>
              <div className="grid gap-4 sm:grid-cols-2">
                <Field
                  label="Type"
                  htmlFor="type"
                  error={errors.type?.message}
                  required
                >
                  <Select id="type" {...register("type")}>
                    {Object.entries(PROJECT_TYPE_LABELS).map(
                      ([value, label]) => (
                        <option key={value} value={value}>
                          {label}
                        </option>
                      ),
                    )}
                  </Select>
                </Field>
                <Field
                  label="Priority"
                  htmlFor="priority"
                  error={errors.priority?.message}
                  required
                >
                  <Select id="priority" {...register("priority")}>
                    {Object.entries(PRIORITY_LABELS).map(([value, label]) => (
                      <option key={value} value={value}>
                        {label}
                      </option>
                    ))}
                  </Select>
                </Field>
                <Field
                  label="Start date"
                  htmlFor="start_date"
                  error={errors.start_date?.message}
                >
                  <Input
                    id="start_date"
                    type="date"
                    {...register("start_date")}
                  />
                </Field>
                <Field
                  label="Deadline"
                  htmlFor="end_date"
                  error={errors.end_date?.message}
                  hint="Drives the Time Counter reminder window."
                >
                  <Input id="end_date" type="date" {...register("end_date")} />
                </Field>
                <Field
                  label="Estimated completion"
                  htmlFor="estimated_completion_date"
                  error={errors.estimated_completion_date?.message}
                  hint="Planned finish date; shown alongside the deadline."
                >
                  <Input
                    id="estimated_completion_date"
                    type="date"
                    {...register("estimated_completion_date")}
                  />
                </Field>
                {projectType === "PRODUCTION" ? (
                  <Field
                    label="Project quantity"
                    htmlFor="quantity"
                    error={errors.quantity?.message}
                    hint="Number of finished units to build."
                    required
                  >
                    <Input
                      id="quantity"
                      type="number"
                      min={1}
                      step={1}
                      {...register("quantity", { valueAsNumber: true })}
                    />
                  </Field>
                ) : null}
              </div>
            </div>
          </Card>

          {projectType === "PRODUCTION" ? (
            <Card>
              <CardHeader
                title="Assigned personnel"
                description="At least one person is required."
                action={
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => members.append({ user_id: "" })}
                  >
                    <Plus className="h-3.5 w-3.5" />
                    Add person
                  </Button>
                }
              />
              <div className="space-y-3 p-5">
                {members.fields.map((field, index) => (
                  <div
                    key={field.id}
                    className="grid gap-3 rounded-xl border border-slate-200 bg-slate-50/50 p-3 sm:grid-cols-[1fr_36px]"
                  >
                    <Field label="Person" htmlFor={`member-${index}`}>
                      <Select
                        id={`member-${index}`}
                        {...register(`members.${index}.user_id`)}
                      >
                        <option value="">Select a person</option>
                        {peopleQuery.data?.map((person) => (
                          <option
                            key={person.id}
                            value={person.id}
                            disabled={
                              selectedUserIds.includes(person.id) &&
                              selectedUserIds.indexOf(person.id) !== index
                            }
                          >
                            {person.name} · {person.email}
                          </option>
                        ))}
                      </Select>
                    </Field>
                    <div className="flex items-end">
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon"
                        onClick={() => members.remove(index)}
                        disabled={members.fields.length === 1}
                        title="Remove person"
                      >
                        <Trash2 className="h-4 w-4 text-red-500" />
                      </Button>
                    </div>
                    {errors.members?.[index]?.user_id?.message ? (
                      <p className="text-xs text-red-600 sm:col-span-2">
                        {errors.members[index]?.user_id?.message}
                      </p>
                    ) : null}
                  </div>
                ))}
                {errors.members?.root?.message || errors.members?.message ? (
                  <p className="text-xs font-medium text-red-600">
                    {errors.members.root?.message ?? errors.members.message}
                  </p>
                ) : null}
                {peopleQuery.isLoading ? (
                  <p className="flex items-center gap-2 text-xs text-slate-500">
                    <Spinner className="h-3.5 w-3.5" /> Loading people…
                  </p>
                ) : null}
              </div>
            </Card>
          ) : (
            <Card>
              <CardHeader
                title="Assigned person"
                description="R&D projects are owned by one person who logs progress manually."
              />
              <div className="space-y-3 p-5">
                <Field
                  label="Assignee"
                  htmlFor="assignee_id"
                  error={errors.assignee_id?.message}
                  hint="This person is added to the project team automatically."
                  required
                >
                  <Select id="assignee_id" {...register("assignee_id")}>
                    <option value="">Select a person</option>
                    {peopleQuery.data?.map((person) => (
                      <option key={person.id} value={person.id}>
                        {person.name} · {person.email}
                      </option>
                    ))}
                  </Select>
                </Field>
                {peopleQuery.isLoading ? (
                  <p className="flex items-center gap-2 text-xs text-slate-500">
                    <Spinner className="h-3.5 w-3.5" /> Loading people…
                  </p>
                ) : null}
              </div>
            </Card>
          )}
        </div>

        <div className="space-y-6">
          <Card>
            <CardHeader
              title="Bill of materials"
              description={
                projectType === "PRODUCTION"
                  ? "Optional at creation. Required quantities are BOM quantity per unit × project quantity."
                  : "Optional. Add a BOM template now or attach one later; direct components are also supported."
              }
              action={
                <Link
                  href="/boms"
                  className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#0f5c73] hover:underline"
                >
                  <Layers className="h-3.5 w-3.5" />
                  Manage templates
                </Link>
              }
            />
            <div className="space-y-4 p-5">
              <Field
                label="BOM template"
                htmlFor="bom_id"
                error={errors.bom_id?.message}
                hint={
                  projectType === "PRODUCTION"
                    ? "Leave empty to start in BOM Preparation and add the BOM later."
                    : "Leave empty to use direct components only."
                }
              >
                <Select id="bom_id" {...register("bom_id")}>
                  <option value="">No BOM template</option>
                  {boms.map((bom) => (
                    <option key={bom.id} value={bom.id}>
                      {bom.name} · {bom.components.length} component
                      {bom.components.length === 1 ? "" : "s"}
                    </option>
                  ))}
                </Select>
              </Field>
              {bomsQuery.isError ? (
                <AlertBanner
                  tone="warning"
                  title="BOM templates could not be loaded"
                >
                  {errorMessage(bomsQuery.error)}
                </AlertBanner>
              ) : null}
              {bomsQuery.isLoading ? (
                <p className="flex items-center gap-2 text-xs text-slate-500">
                  <Spinner className="h-3.5 w-3.5" /> Loading BOM templates…
                </p>
              ) : null}

              {selectedBom && projectType !== "PRODUCTION" ? (
                <div className="rounded-xl border border-slate-200 bg-slate-50/60 p-3">
                  <button
                    type="button"
                    onClick={() => setBomPreviewExpanded((current) => !current)}
                    className="flex w-full items-center justify-between gap-3 text-left"
                    aria-expanded={bomPreviewExpanded}
                  >
                    <span className="min-w-0">
                      <span className="block text-xs font-semibold text-slate-800">
                        {selectedBom.name}
                      </span>
                      <span className="mt-0.5 block text-[11px] text-slate-500">
                        {selectedBom.components.length} component
                        {selectedBom.components.length === 1 ? "" : "s"}
                        {selectedBom.description
                          ? ` · ${selectedBom.description}`
                          : ""}
                      </span>
                    </span>
                    <ChevronDown
                      className={cn(
                        "h-4 w-4 shrink-0 text-slate-400 transition",
                        bomPreviewExpanded && "rotate-180",
                      )}
                    />
                  </button>
                  {selectedBom.components.length === 0 ? (
                    <p className="mt-2 rounded-lg bg-amber-50 px-3 py-2 text-[11px] font-medium text-amber-800">
                      This template has no components. Add components on the BOM
                      templates page or choose another template.
                    </p>
                  ) : bomPreviewExpanded ? (
                    <div className="mt-3 space-y-1.5">
                      {selectedBom.components.map((component) => (
                        <div
                          key={component.id}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-white px-3 py-2 text-[11px]"
                        >
                          <span className="min-w-0">
                            <span className="font-medium text-slate-800">
                              {component.item.name}
                            </span>
                            <span className="ml-1.5 font-mono text-[10px] text-slate-500">
                              {component.item.sku}
                            </span>
                          </span>
                          <span className="text-slate-600">
                            {component.quantity_per_unit} / unit
                          </span>
                        </div>
                      ))}
                    </div>
                  ) : null}
                </div>
              ) : null}

              {projectType === "PRODUCTION" ? (
                <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50 px-4 py-4 text-[11px] leading-5 text-slate-600">
                  {selectedBom ? (
                    <>
                      <strong>{selectedBom.name}</strong> will be attached on
                      save. The project goes to the Store queue for{" "}
                      <strong>Pending Inventory</strong>; the Store team
                      allocates available stock or raises one consolidated
                      purchase request for all shortages.
                    </>
                  ) : (
                    <>
                      No BOM template selected. The project starts in{" "}
                      <strong>BOM Preparation</strong> where an Admin can build
                      the BOM manually or attach a reusable template.
                    </>
                  )}
                </div>
              ) : (
                <div className="space-y-3">
                  <div className="flex items-center justify-between">
                    <p className="text-xs font-semibold text-slate-700">
                      Direct components
                    </p>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() =>
                        components.append({ item_id: "", quantity_required: 1 })
                      }
                      disabled={inventoryQuery.isLoading}
                    >
                      <CirclePlus className="h-3.5 w-3.5" />
                      Add component
                    </Button>
                  </div>
                  {components.fields.length === 0 ? (
                    <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50 px-4 py-5 text-center">
                      <Boxes className="mx-auto h-6 w-6 text-slate-300" />
                      <p className="mt-1.5 text-xs font-semibold text-slate-600">
                        No direct components
                      </p>
                      <p className="mt-0.5 text-[11px] text-slate-500">
                        Add individual components independently of any BOM
                        template.
                      </p>
                    </div>
                  ) : null}
                  {components.fields.map((field, index) => {
                    const watchedLine = watchedComponents[index];
                    const selectedItem = inventoryMap.get(
                      watchedLine?.item_id ?? "",
                    );
                    return (
                      <div
                        key={field.id}
                        className="rounded-xl border border-slate-200 bg-slate-50/50 p-3"
                      >
                        <div className="grid gap-3 sm:grid-cols-[1fr_110px_36px]">
                          <Field
                            label="Inventory item"
                            htmlFor={`component-item-${index}`}
                          >
                            <Controller
                              control={control}
                              name={`components.${index}.item_id`}
                              render={({ field }) => (
                                <SearchableSelect
                                  id={`component-item-${index}`}
                                  value={field.value ?? ""}
                                  onChange={field.onChange}
                                  placeholder="Select an item"
                                  searchPlaceholder="Search by item name or SKU"
                                  emptyMessage="No inventory items match your search"
                                  options={inventory.map((item) => ({
                                    value: item.id,
                                    label: `${item.sku} · ${item.name} (${item.quantity_available} available)`,
                                    disabled:
                                      selectedComponentItemIds.includes(
                                        item.id,
                                      ) &&
                                      selectedComponentItemIds.indexOf(
                                        item.id,
                                      ) !== index,
                                  }))}
                                />
                              )}
                            />
                          </Field>
                          <Field
                            label="Quantity"
                            htmlFor={`component-qty-${index}`}
                          >
                            <Input
                              id={`component-qty-${index}`}
                              type="number"
                              min={1}
                              step={1}
                              {...register(
                                `components.${index}.quantity_required`,
                                {
                                  valueAsNumber: true,
                                },
                              )}
                            />
                          </Field>
                          <div className="flex items-end">
                            <Button
                              type="button"
                              variant="ghost"
                              size="icon"
                              onClick={() => components.remove(index)}
                              title="Remove component"
                            >
                              <Trash2 className="h-4 w-4 text-red-500" />
                            </Button>
                          </div>
                        </div>
                        {errors.components?.[index]?.item_id?.message ||
                        errors.components?.[index]?.quantity_required
                          ?.message ? (
                          <p className="mt-2 text-xs text-red-600">
                            {errors.components[index]?.item_id?.message ??
                              errors.components[index]?.quantity_required
                                ?.message}
                          </p>
                        ) : selectedItem ? (
                          <p className="mt-2 text-[11px] text-slate-500">
                            Available now:{" "}
                            <strong className="text-slate-800">
                              {selectedItem.quantity_available} units
                            </strong>
                            {(watchedLine?.quantity_required || 0) >
                            selectedItem.quantity_available ? (
                              <span className="ml-2 font-semibold text-amber-700">
                                Shortage of{" "}
                                {(watchedLine?.quantity_required || 0) -
                                  selectedItem.quantity_available}{" "}
                                units
                              </span>
                            ) : null}
                          </p>
                        ) : null}
                      </div>
                    );
                  })}
                  {errors.components?.root?.message ||
                  errors.components?.message ? (
                    <p className="text-xs font-medium text-red-600">
                      {errors.components.root?.message ??
                        errors.components.message}
                    </p>
                  ) : null}
                  {inventoryQuery.isError ? (
                    <AlertBanner
                      tone="warning"
                      title="Inventory could not be loaded"
                    >
                      {errorMessage(inventoryQuery.error)}
                    </AlertBanner>
                  ) : null}
                  <p className="text-[11px] leading-5 text-slate-500">
                    Allocation is best-effort on save. Direct components are
                    added to the project BOM lines and can be edited later; an
                    item cannot appear in both the template and direct
                    components.
                  </p>
                </div>
              )}
            </div>
          </Card>

          <AlertBanner tone="info" title="What happens on save?">
            {projectType === "PRODUCTION" ? (
              <ul className="mt-1 space-y-1.5 text-xs leading-5">
                <li className="flex gap-2">
                  <ClipboardCheck className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  With a BOM template, quantity requirements are calculated as
                  BOM quantity per unit × project quantity and sent to Store for
                  allocation.
                </li>
                <li className="flex gap-2">
                  <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  The Store team allocates available stock or raises one
                  consolidated purchase request for all shortage components.
                  Without a BOM template the project starts in BOM Preparation.
                </li>
                <li className="flex gap-2">
                  <UserRound className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  After production starts, stage quantities in Store,
                  Production, Testing, Quality, and Dispatch drive progress.
                </li>
              </ul>
            ) : (
              <ul className="mt-1 space-y-1.5 text-xs leading-5">
                <li className="flex gap-2">
                  <ClipboardCheck className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  The assigned person logs milestone and progress updates;
                  percentage progress is optional.
                </li>
                <li className="flex gap-2">
                  <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />A BOM template
                  and direct components are both optional and can be combined,
                  with allocation performed on a best-effort basis.
                </li>
                <li className="flex gap-2">
                  <UserRound className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  An Admin signs off the project as completed when the work is
                  finished.
                </li>
              </ul>
            )}
          </AlertBanner>

          <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
            <Link href="/projects" className={buttonClass("outline")}>
              Cancel
            </Link>
            <Button type="submit" loading={createProject.isPending}>
              Create project
            </Button>
          </div>
        </div>
      </form>
    </div>
  );
}
