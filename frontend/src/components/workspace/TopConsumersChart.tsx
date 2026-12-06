import React, { useState } from 'react';
import { Card } from '../ui/Card';
import { useTheme } from '../ui/ThemeContext';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  PieChart,
  Pie,
  XAxis,
  YAxis,
  Tooltip,
  Legend,
  Cell
} from 'recharts';
import { PowerComponent } from '../../types/api';
import { BarChart2, PieChart as PieChartIcon } from 'lucide-react';

interface TopConsumersChartProps {
  consumers: PowerComponent[];
  statsResetWarning?: string | null;
  metric?: 'mah' | 'events';
}

const COLORS = [
  '#ef4444',
  '#f97316',
  '#f59e0b',
  '#6366f1',
  '#8b5cf6',
  '#3b82f6',
  '#10b981',
  '#14b8a6'
];

export const TopConsumersChart: React.FC<TopConsumersChartProps> = ({ consumers, statsResetWarning, metric = 'mah' }) => {
  const { theme } = useTheme();
  const isLight = theme === 'light';
  const [chartType, setChartType] = useState<'bar' | 'pie'>('bar');
  const isEvents = metric === 'events';
  const unitLabel = isEvents ? 'events' : 'mAh';
  const chartTitle = isEvents ? 'Top Active Wakeup Drivers (Events)' : 'Top Energy Drainers (mAh)';

  if (!consumers || consumers.length === 0) {
    return (
      <Card className="p-6 flex flex-col items-center justify-center text-center text-slate-400 text-sm h-[340px] space-y-2">
        <div className="font-semibold text-slate-200">
          {statsResetWarning
            ? 'Per-component mAh breakdown unavailable'
            : 'No power drain subsystem breakdown available.'}
        </div>
        {statsResetWarning && (
          <p className="text-xs text-amber-300/90 max-w-md leading-relaxed">
            Android reset batterystats power counters after charging. Use Standby Forensics & Kernel Wakeups above for accurate attribution.
          </p>
        )}
      </Card>
    );
  }

  const topItems = consumers.slice(0, 8).map((c) => ({
    ...c,
    mahRounded: Math.round((c.mah || 0) * 10) / 10
  }));

  return (
    <Card className="p-4 flex flex-col h-[340px] min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
        <div className="flex items-center gap-2 min-w-0">
          <h3 title={chartTitle} className="text-sm font-semibold text-slate-200 truncate">{chartTitle}</h3>
          <span className="text-xs text-slate-500 shrink-0">({topItems.length})</span>
          {isEvents && (
            <span
              title="Android reset batterystats mAh counters after charging. Showing 100%-coverage in-window Battery History activity events (wakeups, wakelocks, jobs, syncs) instead."
              className="text-[10px] px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30 font-medium shrink-0"
            >
              Stats Reset Fallback
            </span>
          )}
        </div>

        {/* Inline Bar / Pie Chart Toggle */}
        <div className="flex items-center bg-slate-900 border border-slate-800 rounded-lg p-0.5">
          <button
            type="button"
            onClick={() => setChartType('bar')}
            title="Bar Chart view"
            className={`flex items-center gap-1 px-2 py-1 rounded text-[11px] font-medium transition-colors ${
              chartType === 'bar'
                ? 'bg-indigo-600/20 text-indigo-300 border border-indigo-500/30'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <BarChart2 className="w-3 h-3" />
            <span>Bar Chart</span>
          </button>
          <button
            type="button"
            onClick={() => setChartType('pie')}
            title="Pie Chart view"
            className={`flex items-center gap-1 px-2 py-1 rounded text-[11px] font-medium transition-colors ${
              chartType === 'pie'
                ? 'bg-indigo-600/20 text-indigo-300 border border-indigo-500/30'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <PieChartIcon className="w-3 h-3" />
            <span>Pie Chart</span>
          </button>
        </div>
      </div>

      <div className="flex-1 w-full min-h-0">
        <ResponsiveContainer width="100%" height="100%">
          {chartType === 'bar' ? (
            <BarChart
              data={topItems}
              layout="vertical"
              margin={{ top: 4, right: 24, left: 4, bottom: 4 }}
            >
              <XAxis type="number" stroke="#64748b" fontSize={11} tickLine={false} unit={` ${unitLabel}`} />
              <YAxis
                type="category"
                dataKey="component"
                stroke={isLight ? '#475569' : '#94a3b8'}
                fontSize={11}
                tickLine={false}
                width={155}
                tickFormatter={(val: string) =>
                  val && val.length > 22 ? `${val.slice(0, 20)}…` : val || ''
                }
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: isLight ? '#ffffff' : '#0f172a',
                  borderColor: isLight ? '#cbd5e1' : '#334155',
                  borderRadius: '0.5rem',
                  fontSize: '12px',
                  color: isLight ? '#0f172a' : '#f8fafc'
                }}
                itemStyle={{ color: isLight ? '#0f172a' : '#f1f5f9' }}
                labelStyle={{ color: isLight ? '#475569' : '#94a3b8' }}
                formatter={(val: any) => [`${val} ${unitLabel}`, isEvents ? 'Activity' : 'Drain']}
              />
              <Bar dataKey="mahRounded" radius={[0, 4, 4, 0]}>
                {topItems.map((_entry, index) => (
                  <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                ))}
              </Bar>
            </BarChart>
          ) : (
            <PieChart>
              <Pie
                data={topItems}
                dataKey="mahRounded"
                nameKey="component"
                cx="50%"
                cy="40%"
                innerRadius="40%"
                outerRadius="66%"
                paddingAngle={2}
              >
                {topItems.map((_entry, index) => (
                  <Cell key={`pie-cell-${index}`} fill={COLORS[index % COLORS.length]} />
                ))}
              </Pie>
              <Tooltip
                contentStyle={{
                  backgroundColor: isLight ? '#ffffff' : '#0f172a',
                  borderColor: isLight ? '#cbd5e1' : '#334155',
                  borderRadius: '0.5rem',
                  fontSize: '12px',
                  color: isLight ? '#0f172a' : '#f8fafc'
                }}
                itemStyle={{ color: isLight ? '#0f172a' : '#f1f5f9' }}
                labelStyle={{ color: isLight ? '#475569' : '#94a3b8' }}
                formatter={(val: any) => [`${val} ${unitLabel}`, isEvents ? 'Activity' : 'Drain']}
              />
              <Legend
                iconSize={8}
                wrapperStyle={{ fontSize: '10px', lineHeight: '14px', paddingTop: '6px', color: isLight ? '#475569' : '#94a3b8' }}
                formatter={(value: string) =>
                  value && value.length > 20 ? `${value.slice(0, 18)}…` : value
                }
              />
            </PieChart>
          )}
        </ResponsiveContainer>
      </div>
    </Card>
  );
};
