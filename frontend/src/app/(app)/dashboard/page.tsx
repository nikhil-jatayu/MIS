"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  BellRing,
  Boxes,
  CheckCircle2,
  CircleDashed,
  ClipboardList,
  Clock3,
  Factory,
  FolderKanban,
  PackageOpen,
  Plus,
  ShieldAlert,
  ShieldCheck,
  ShoppingCart,
  Users,
  Wrench,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { AlertTypeBadge, ProjectStatusBadge } from "@/components/badges";
import { DashboardSkeleton } from "@/components/loading-skeletons";
import {
  AlertBanner,
  Button,
  Card,
  CardHeader,
  EmptyState,
  PageHeader,
  ProgressBar,
} from "@/components/ui";
import { apiFetch, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { DashboardSummary, Project, ProjectStatus } from "@/lib/types";
import {
  buttonClass,
  cn,
  departmentLabel,
  formatDate,
  formatDateTime,
  pluralise,
  PROJECT_STATUS_LABELS,
} from "@/lib/utils";

interface StatDefinition {
  label: string;
  value: number;
  icon: LucideIcon;
  tone: string;
  hint?: string;
  href?: string;
}

export default function DashboardPage() {
  const { user } = useAuth();
  const query = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => apiFetch<DashboardSummary>("/dashboard"),
    enabled: Boolean(user),
    refetchInterval: 60_000,
  });

  if (!user) return null;

  if (query.isLoading) {
    return <DashboardSkeleton />;
  }

  if (query.isError || !query.data) {
    return (
      <div>
        <PageHeader title="Dashboard" />
        <AlertBanner
          tone="danger"
          title="Dashboard unavailable"
          action={
            <Button variant="outline" size="sm" onClick={() => query.refetch()}>
              Retry
            </Button>
          }
        >
          {errorMessage(query.error)}
        </AlertBanner>
      </div>
    );
  }

  const {
    stats,
    recent_projects,
    recent_alerts,
    production,
    department_progress,
  } = query.data;
  const roleCopy = {
    SUPER_ADMIN: {
      eyebrow: "Executive overview",
      title: `Good to see you, ${user.name.split(" ")[0]}`,
      description:
        "System-wide health across projects, inventory, purchasing, and Time Counter escalations.",
    },
    ADMIN: {
      eyebrow: "Operations overview",
      title: `Good to see you, ${user.name.split(" ")[0]}`,
      description:
        "Track project readiness, inventory constraints, purchase approvals, and production flow.",
    },
    USER: {
      eyebrow: "My workspace",
      title: `Welcome, ${user.name.split(" ")[0]}`,
      description:
        "Your assigned projects, progress updates, purchase requests, and deadline alerts.",
    },
  }[user.role];

  const commonStats: StatDefinition[] = [
    {
      label: "Total projects",
      value: stats.projects_total,
      icon: FolderKanban,
      tone: "bg-sky-50 text-sky-700",
      href: "/projects",
    },
    {
      label: "Active projects",
      value: stats.projects_active,
      icon: Activity,
      tone: "bg-teal-50 text-teal-700",
      href: "/projects",
    },
    {
      label: "Completed",
      value: stats.projects_completed,
      icon: CheckCircle2,
      tone: "bg-emerald-50 text-emerald-700",
      href: "/projects?status=COMPLETED",
    },
    {
      label: "Unread alerts",
      value: stats.unread_alerts,
      icon: BellRing,
      tone: "bg-amber-50 text-amber-700",
      href: "/alerts",
    },
  ];

  const roleStats: Record<typeof user.role, StatDefinition[]> = {
    SUPER_ADMIN: [
      ...commonStats,
      {
        label: "Escalated alerts",
        value: stats.escalated_alerts,
        icon: ShieldAlert,
        tone: "bg-red-50 text-red-700",
        href: "/alerts",
      },
      {
        label: "Pending purchases",
        value: stats.pending_purchase_requests,
        icon: ShoppingCart,
        tone: "bg-orange-50 text-orange-700",
        href: "/purchases?status=PENDING",
      },
      {
        label: "Active users",
        value: stats.users_total,
        icon: Users,
        tone: "bg-violet-50 text-violet-700",
        href: "/users",
      },
      {
        label: "Inventory items",
        value: stats.inventory_items,
        icon: Boxes,
        tone: "bg-slate-100 text-slate-700",
        href: "/inventory",
      },
    ],
    ADMIN: [
      ...commonStats,
      {
        label: "Pending inventory",
        value: stats.pending_inventory,
        icon: Clock3,
        tone: "bg-amber-50 text-amber-700",
        href: "/projects?status=PENDING_INVENTORY",
      },
      {
        label: "Pending purchases",
        value: stats.pending_purchase_requests,
        icon: ShoppingCart,
        tone: "bg-orange-50 text-orange-700",
        href: "/purchases?status=PENDING",
      },
      {
        label: "Testing",
        value: stats.testing,
        icon: ClipboardList,
        tone: "bg-violet-50 text-violet-700",
        href: "/projects?status=TESTING",
      },
      {
        label: "Awaiting delivery",
        value: stats.awaiting_delivery,
        icon: PackageOpen,
        tone: "bg-indigo-50 text-indigo-700",
        href: "/projects?status=AWAITING_DELIVERY",
      },
    ],
    USER: [
      {
        label: "Assigned to me",
        value: stats.projects_assigned,
        icon: FolderKanban,
        tone: "bg-sky-50 text-sky-700",
        href: "/projects?assigned=1",
      },
      {
        label: "Active projects",
        value: stats.projects_active,
        icon: Activity,
        tone: "bg-teal-50 text-teal-700",
        href: "/projects",
      },
      {
        label: "Unread alerts",
        value: stats.unread_alerts,
        icon: BellRing,
        tone: "bg-amber-50 text-amber-700",
        href: "/alerts",
      },
      {
        label: "Pending purchases",
        value: stats.pending_purchase_requests,
        icon: ShoppingCart,
        tone: "bg-orange-50 text-orange-700",
        href: "/purchases?status=PENDING",
      },
      {
        label: "In production",
        value: stats.in_production,
        icon: Wrench,
        tone: "bg-indigo-50 text-indigo-700",
        href: "/projects?status=IN_PRODUCTION",
      },
      {
        label: "Testing",
        value: stats.testing,
        icon: ClipboardList,
        tone: "bg-violet-50 text-violet-700",
        href: "/projects?status=TESTING",
      },
      {
        label: "R&D in progress",
        value: stats.rnd_in_progress,
        icon: Activity,
        tone: "bg-lime-50 text-lime-700",
        href: "/projects?status=IN_PROGRESS",
      },
      {
        label: "Ready for production",
        value: stats.ready_for_production,
        icon: PackageOpen,
        tone: "bg-emerald-50 text-emerald-700",
        href: "/projects?status=READY_FOR_PRODUCTION",
      },
      {
        label: "Completed",
        value: stats.projects_completed,
        icon: CheckCircle2,
        tone: "bg-slate-100 text-slate-700",
        href: "/projects?status=COMPLETED",
      },
    ],
  };

  return (
    <div className="animate-rise-in">
      <PageHeader
        eyebrow={roleCopy.eyebrow}
        title={roleCopy.title}
        description={roleCopy.description}
        actions={
          user.role === "USER" ? (
            <Link
              href="/projects?assigned=1"
              className={buttonClass("primary")}
            >
              View my projects
              <ArrowRight className="h-4 w-4" />
            </Link>
          ) : (
            <Link href="/projects/new" className={buttonClass("primary")}>
              <Plus className="h-4 w-4" />
              New project
            </Link>
          )
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {roleStats[user.role].map((stat) => (
          <StatCard key={stat.label} stat={stat} />
        ))}
      </div>

      <Card className="mt-6">
        <CardHeader
          title="Production overview"
          description={`Month to date · ${formatDate(production.period_start)} – ${formatDate(production.period_end)}`}
          action={
            <Link
              href="/production/summary"
              className="inline-flex items-center gap-1 text-xs font-semibold text-[#0f5c73] hover:underline"
            >
              Open production
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          }
        />
        <div className="grid gap-3 border-b border-slate-100 p-4 sm:grid-cols-3">
          <DashboardMetric
            label="Production entries"
            value={production.entries_count}
            icon={Factory}
            href="/production/log"
          />
          <DashboardMetric
            label="Open actions"
            value={production.open_actions}
            icon={ClipboardList}
            href="/production/actions"
          />
          <DashboardMetric
            label="Overdue actions"
            value={production.overdue_actions}
            icon={AlertTriangle}
            href="/production/actions?overdue=1"
          />
        </div>
        {production.units.length === 0 ? (
          <div className="px-5 py-6 text-center">
            <Factory className="mx-auto h-5 w-5 text-slate-300" />
            <p className="mt-2 text-xs font-semibold text-slate-700">
              No production entries this month
            </p>
            <p className="mt-1 text-[11px] text-slate-500">
              Production quantities and quality indicators will appear here
              after entries are recorded.
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[680px] text-left text-xs">
              <thead className="bg-slate-50 text-[10px] tracking-wide text-slate-500 uppercase">
                <tr>
                  <th className="px-5 py-3 font-semibold">Unit</th>
                  <th className="px-4 py-3 text-right font-semibold">
                    Entries
                  </th>
                  <th className="px-4 py-3 text-right font-semibold">
                    Planned
                  </th>
                  <th className="px-4 py-3 text-right font-semibold">Actual</th>
                  <th className="px-4 py-3 text-right font-semibold">
                    First-pass yield
                  </th>
                  <th className="px-5 py-3 text-right font-semibold">
                    Rework rate
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {production.units.map((unit) => (
                  <tr key={unit.unit_of_measure}>
                    <td className="px-5 py-3 font-semibold text-slate-800">
                      {unit.unit_of_measure}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-slate-600">
                      {unit.entries_count}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-slate-600">
                      {formatProductionQuantity(unit.planned_quantity)}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums font-semibold text-slate-800">
                      {formatProductionQuantity(unit.actual_quantity)}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-slate-600">
                      {formatPercent(unit.first_pass_yield_percent)}
                    </td>
                    <td className="px-5 py-3 text-right tabular-nums text-slate-600">
                      {formatPercent(unit.rework_rate_percent)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card className="mt-6">
        <CardHeader
          title="Department progress"
          description="Overall completed / received quantities across active production stages"
        />
        {department_progress.length === 0 ? (
          <div className="px-5 py-6 text-center">
            <Factory className="mx-auto h-5 w-5 text-slate-300" />
            <p className="mt-2 text-xs font-semibold text-slate-700">
              No active production stages yet
            </p>
            <p className="mt-1 text-[11px] text-slate-500">
              Department quantities will appear here after production projects
              start.
            </p>
          </div>
        ) : (
          <div className="grid gap-3 p-4 sm:grid-cols-2 xl:grid-cols-3">
            {department_progress.map((item) => (
              <div
                key={item.department}
                className="rounded-lg border border-slate-100 bg-slate-50/60 p-3"
              >
                <div className="flex items-center justify-between gap-2">
                  <p className="text-xs font-semibold text-slate-800">
                    {departmentLabel(item.department)}
                  </p>
                  <p className="text-xs font-bold text-slate-700">
                    {item.progress_percent}%
                  </p>
                </div>
                <ProgressBar value={item.progress_percent} className="mt-2" />
                <p className="mt-1.5 text-[11px] text-slate-500">
                  {formatProductionQuantity(item.quantity_completed)} /{" "}
                  {formatProductionQuantity(item.quantity_received)} units ·{" "}
                  {pluralise(item.project_count ?? 0, "project")}
                </p>
              </div>
            ))}
          </div>
        )}
      </Card>

      <div className="mt-6 grid gap-6 xl:grid-cols-[1.45fr_1fr]">
        <Card>
          <CardHeader
            title="Recent projects"
            description="Latest project activity across the portfolio"
            action={
              <Link
                href="/projects"
                className="inline-flex items-center gap-1 text-xs font-semibold text-[#0f5c73] hover:underline"
              >
                View all
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            }
          />
          {recent_projects.length === 0 ? (
            <EmptyState
              icon={<FolderKanban className="h-5 w-5" />}
              title="No projects yet"
              description={
                user.role === "USER"
                  ? "Projects you are assigned to will appear here."
                  : "Create the first project to start the order-intake workflow."
              }
              action={
                user.role !== "USER" ? (
                  <Link
                    href="/projects/new"
                    className={buttonClass("primary", "sm")}
                  >
                    <Plus className="h-3.5 w-3.5" />
                    Create project
                  </Link>
                ) : undefined
              }
            />
          ) : (
            <div className="divide-y divide-slate-100">
              {recent_projects.map((project) => (
                <Link
                  key={project.id}
                  href={`/projects/${project.id}`}
                  className="group flex flex-wrap items-center gap-3 px-5 py-3.5 transition hover:bg-slate-50"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="truncate text-sm font-semibold text-slate-900 group-hover:text-[#0f5c73]">
                        {project.name}
                      </p>
                      <ProjectStatusBadge status={project.status} />
                    </div>
                    <p className="mt-1 text-[11px] text-slate-500">
                      {project.members.length} assigned ·{" "}
                      {project.end_date
                        ? `Due ${formatDate(project.end_date)}`
                        : "No deadline"}
                    </p>
                  </div>
                  <div className="w-28">
                    <div className="mb-1 flex items-center justify-between text-[10px] text-slate-500">
                      <span>{project.progress_percent}%</span>
                      <span>{projectReadinessLabel(project)}</span>
                    </div>
                    <ProgressBar value={project.progress_percent} />
                  </div>
                  <ArrowRight className="h-4 w-4 text-slate-300 group-hover:text-[#0f5c73]" />
                </Link>
              ))}
            </div>
          )}
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader
              title="Recent alerts"
              description="Time Counter notifications for you"
              action={
                <Link
                  href="/alerts"
                  className="text-xs font-semibold text-[#0f5c73] hover:underline"
                >
                  View all
                </Link>
              }
            />
            {recent_alerts.length === 0 ? (
              <EmptyState
                icon={<BellRing className="h-5 w-5" />}
                title="No alerts"
                description="Your Time Counter notifications will appear here."
              />
            ) : (
              <div className="divide-y divide-slate-100">
                {recent_alerts.map((alert) => (
                  <Link
                    key={alert.id}
                    href={`/projects/${alert.project_id}`}
                    className={cn(
                      "block px-5 py-3 transition hover:bg-slate-50",
                      !alert.is_read && "bg-teal-50/40",
                    )}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <AlertTypeBadge type={alert.type} />
                      <span className="text-[10px] text-slate-400">
                        {formatDateTime(alert.created_at)}
                      </span>
                    </div>
                    <p className="mt-1.5 line-clamp-2 text-xs leading-5 text-slate-600">
                      {alert.message}
                    </p>
                  </Link>
                ))}
              </div>
            )}
          </Card>
        </div>
      </div>

      <Card className="mt-6">
        <CardHeader
          title="Project pipeline"
          description="Snapshot of projects by current workflow stage"
        />
        <div className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-6">
          {(
            [
              {
                status: "BOM_VERIFICATION",
                count: stats.bom_verification,
                icon: CircleDashed,
              },
              {
                status: "BOM_PREPARATION",
                count: stats.bom_preparation,
                icon: ClipboardList,
              },
              {
                status: "PENDING_INVENTORY",
                count: stats.pending_inventory,
                icon: Clock3,
              },
              {
                status: "READY_FOR_PRODUCTION",
                count: stats.ready_for_production,
                icon: PackageOpen,
              },
              {
                status: "AWAITING_DELIVERY",
                count: stats.awaiting_delivery,
                icon: AlertTriangle,
              },
              {
                status: "IN_PRODUCTION",
                count: stats.in_production,
                icon: Wrench,
              },
              { status: "TESTING", count: stats.testing, icon: ClipboardList },
              { status: "QUALITY", count: stats.quality, icon: ShieldCheck },
              { status: "DISPATCH", count: stats.dispatch, icon: Boxes },
              {
                status: "IN_PROGRESS",
                count: stats.rnd_in_progress,
                icon: Activity,
              },
              ...(stats.in_testing > 0
                ? [
                    {
                      status: "IN_TESTING" as const,
                      count: stats.in_testing,
                      icon: ClipboardList,
                    },
                  ]
                : []),
            ] satisfies {
              status: ProjectStatus;
              count: number;
              icon: LucideIcon;
            }[]
          ).map(({ status, count, icon: Icon }) => (
            <Link
              key={status}
              href={`/projects?status=${status}`}
              className="flex items-center gap-3 rounded-lg border border-slate-100 bg-slate-50/60 px-3 py-3 transition hover:border-teal-200 hover:bg-teal-50/40"
            >
              <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-white text-slate-500 shadow-sm">
                <Icon className="h-4 w-4" />
              </span>
              <div>
                <p className="text-lg leading-5 font-bold text-slate-900">
                  {count}
                </p>
                <p className="text-[10px] text-slate-500">
                  {status === "IN_PROGRESS"
                    ? "R&D in progress"
                    : PROJECT_STATUS_LABELS[status]}
                </p>
              </div>
            </Link>
          ))}
        </div>
      </Card>
    </div>
  );
}

function DashboardMetric({
  label,
  value,
  icon: Icon,
  href,
}: {
  label: string;
  value: number;
  icon: LucideIcon;
  href: string;
}) {
  return (
    <Link
      href={href}
      className="flex items-center gap-3 rounded-lg border border-slate-100 bg-slate-50/70 px-3 py-3 transition hover:border-teal-200 hover:bg-teal-50/40"
    >
      <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-white text-[#0f5c73] shadow-sm">
        <Icon className="h-4 w-4" />
      </span>
      <span>
        <span className="block text-lg leading-5 font-bold tabular-nums text-slate-900">
          {value}
        </span>
        <span className="mt-0.5 block text-[10px] text-slate-500">{label}</span>
      </span>
    </Link>
  );
}

function projectReadinessLabel(project: Project) {
  if (project.type === "RND") {
    return project.assignee ? project.assignee.name.split(" ")[0] : "R&D";
  }
  if (project.bom_lines.length === 0) return "No BOM";
  return project.shortage_count ? "Shortage" : "Ready";
}

function formatProductionQuantity(value: number) {
  return new Intl.NumberFormat("en-IN", {
    maximumFractionDigits: 3,
  }).format(value);
}

function formatPercent(value: number | null) {
  return value === null ? "—" : `${value.toFixed(2)}%`;
}

function StatCard({ stat }: { stat: StatDefinition }) {
  const Icon = stat.icon;
  const content: ReactNode = (
    <Card className="h-full p-4 transition hover:border-teal-300 hover:shadow-md">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-[11px] font-medium text-slate-500">{stat.label}</p>
          <p className="mt-1 text-2xl font-bold tracking-tight text-slate-900">
            {stat.value}
          </p>
          {stat.hint ? (
            <p className="mt-0.5 text-[10px] text-slate-400">{stat.hint}</p>
          ) : null}
        </div>
        <span
          className={cn(
            "flex h-9 w-9 items-center justify-center rounded-lg",
            stat.tone,
          )}
        >
          <Icon className="h-4 w-4" />
        </span>
      </div>
    </Card>
  );

  return stat.href ? <Link href={stat.href}>{content}</Link> : content;
}
