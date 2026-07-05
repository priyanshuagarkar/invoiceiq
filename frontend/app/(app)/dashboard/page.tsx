"use client";

import {
  BarChart,
  Bar,
  Cell,
  PieChart,
  Pie,
  Tooltip,
  ResponsiveContainer,
  XAxis,
  YAxis,
  CartesianGrid,
  Legend,
} from "recharts";
import { DollarSign, FileText, Clock, TrendingUp } from "lucide-react";
import { useDashboard } from "@/lib/hooks/useReports";
import { PageLoading } from "@/components/ui/LoadingSpinner";
import { ErrorState } from "@/components/ui/ErrorState";
import { formatCurrency } from "@/lib/utils";

const PIE_COLORS = [
  "#3b82f6", "#22c55e", "#f59e0b", "#ef4444",
  "#8b5cf6", "#06b6d4", "#f97316", "#84cc16",
];

function KPICard({
  icon: Icon,
  label,
  value,
  sub,
  color = "text-primary",
}: {
  icon: React.ElementType;
  label: string;
  value: string;
  sub?: string;
  color?: string;
}) {
  return (
    <div className="rounded-lg border border-border bg-card p-5 shadow-sm">
      <div className="flex items-center justify-between">
        <p className="text-sm font-medium text-muted-foreground">{label}</p>
        <Icon className={`h-5 w-5 ${color}`} aria-hidden="true" />
      </div>
      <p className="mt-2 text-3xl font-bold tracking-tight">{value}</p>
      {sub && <p className="mt-1 text-xs text-muted-foreground">{sub}</p>}
    </div>
  );
}

export default function DashboardPage() {
  const { data: kpis, isLoading, error, refetch } = useDashboard();

  if (isLoading) return <PageLoading />;
  if (error) return <ErrorState error={error} onRetry={() => void refetch()} />;
  if (!kpis) return null;

  const pieData = kpis.status_breakdown
    .filter((s) => s.count > 0)
    .map((s) => ({ name: s.status, value: s.count }));

  return (
    <div className="space-y-6">
      <h2 className="text-2xl font-bold tracking-tight">Dashboard</h2>

      {/* KPI Cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KPICard
          icon={FileText}
          label="Total Invoices"
          value={kpis.total_invoices.toLocaleString()}
          sub="All time"
        />
        <KPICard
          icon={Clock}
          label="Pending Approval"
          value={kpis.pending_approval.toLocaleString()}
          sub="Awaiting action"
          color="text-orange-500"
        />
        <KPICard
          icon={TrendingUp}
          label="Auto-Approve Rate"
          value={`${kpis.auto_approve_rate_pct.toFixed(1)}%`}
          sub="No human review needed"
          color="text-green-500"
        />
        <KPICard
          icon={DollarSign}
          label="Cost Savings"
          value={
            kpis.estimated_cost_savings_usd != null
              ? formatCurrency(kpis.estimated_cost_savings_usd)
              : "—"
          }
          sub="vs. manual processing"
          color="text-green-600"
        />
      </div>

      {/* Charts row */}
      <div className="grid gap-6 lg:grid-cols-2">
        {/* Status breakdown donut */}
        <div className="rounded-lg border border-border bg-card p-5 shadow-sm">
          <h3 className="mb-4 text-sm font-semibold">Invoice Status Breakdown</h3>
          {pieData.length === 0 ? (
            <p className="py-12 text-center text-sm text-muted-foreground">
              No invoices yet
            </p>
          ) : (
            <ResponsiveContainer width="100%" height={260}>
              <PieChart>
                <Pie
                  data={pieData}
                  cx="50%"
                  cy="50%"
                  innerRadius={60}
                  outerRadius={100}
                  paddingAngle={3}
                  dataKey="value"
                  label={({ name, percent }) =>
                    `${name} ${(percent * 100).toFixed(0)}%`
                  }
                  labelLine={false}
                >
                  {pieData.map((_, index) => (
                    <Cell
                      key={index}
                      fill={PIE_COLORS[index % PIE_COLORS.length]}
                    />
                  ))}
                </Pie>
                <Tooltip />
              </PieChart>
            </ResponsiveContainer>
          )}
        </div>

        {/* Status bar chart */}
        <div className="rounded-lg border border-border bg-card p-5 shadow-sm">
          <h3 className="mb-4 text-sm font-semibold">Count by Status</h3>
          <ResponsiveContainer width="100%" height={260}>
            <BarChart
              data={kpis.status_breakdown.filter((s) => s.count > 0)}
              margin={{ top: 0, right: 8, left: 0, bottom: 60 }}
            >
              <CartesianGrid strokeDasharray="3 3" className="stroke-border" />
              <XAxis
                dataKey="status"
                tick={{ fontSize: 11 }}
                angle={-35}
                textAnchor="end"
                interval={0}
              />
              <YAxis tick={{ fontSize: 12 }} allowDecimals={false} />
              <Tooltip />
              <Bar dataKey="count" fill="#3b82f6" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Summary row */}
      <div className="rounded-lg border border-border bg-card p-5 shadow-sm">
        <h3 className="mb-3 text-sm font-semibold">Processing Summary</h3>
        <dl className="grid gap-y-2 text-sm sm:grid-cols-3">
          <div>
            <dt className="text-muted-foreground">Processed</dt>
            <dd className="font-medium">{kpis.processed_count}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Failed</dt>
            <dd className="font-medium text-destructive">{kpis.failed_count}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Avg. processing time</dt>
            <dd className="font-medium">
              {kpis.avg_processing_time_seconds != null
                ? `${kpis.avg_processing_time_seconds.toFixed(0)}s`
                : "—"}
            </dd>
          </div>
        </dl>
      </div>
    </div>
  );
}
