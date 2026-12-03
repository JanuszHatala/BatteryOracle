import React, { useState, useEffect, useCallback } from 'react';
import { api } from '../../api/client';
import { AgentMemoryItem, DeviceBrainCard } from '../../types/api';
import { Card } from '../ui/Card';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { useDialog } from '../ui/DialogContext';
import { Brain, Pin, PinOff, Trash2, Edit3, Check, X, Minimize2, Plus, Search, Archive } from 'lucide-react';

interface AgentBrainPanelProps {
  initialDeviceKey?: string;
}

const CATEGORY_LABELS: Record<string, string> = {
  monitoring_rule: 'Standing Monitoring Rule',
  os_revert_indicator: 'OS Revert Indicator',
  executed_adb: 'Executed ADB Command',
  ineffective_mitigation: 'Ineffective Mitigation (FGS/FCM)',
  user_preference: 'User Preference',
  environment_fact: 'Environment Fact',
  recurring_culprit: 'Recurring Culprit'
};

function formatFriendlyTimestamp(raw?: string | null): string {
  if (!raw) return '';
  const normalized = raw.trim().replace(' ', 'T');
  const d = new Date(normalized);
  if (isNaN(d.getTime())) return raw;
  const now = new Date();
  const sameYear = d.getFullYear() === now.getFullYear();
  return d.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    ...(sameYear ? {} : { year: 'numeric' }),
    hour: '2-digit',
    minute: '2-digit',
    hour12: false
  });
}

export const AgentBrainPanel: React.FC<AgentBrainPanelProps> = ({ initialDeviceKey }) => {
  const { showError, confirm } = useDialog();
  const [cards, setCards] = useState<DeviceBrainCard[]>([]);
  const [memories, setMemories] = useState<AgentMemoryItem[]>([]);
  const [deviceFilter, setDeviceFilter] = useState<string>(initialDeviceKey || '');
  const [categoryFilter, setCategoryFilter] = useState<string>('');
  const [statusFilter, setStatusFilter] = useState<string>('active');
  const [searchQ, setSearchQ] = useState<string>('');
  const [loading, setLoading] = useState(false);
  const [compacting, setCompacting] = useState(false);

  const [editingId, setEditingId] = useState<number | null>(null);
  const [editText, setEditText] = useState<string>('');

  const [showAdd, setShowAdd] = useState(false);
  const [newDevice, setNewDevice] = useState(initialDeviceKey || 'Google Blazer');
  const [newCategory, setNewCategory] = useState('user_preference');
  const [newEntity, setNewEntity] = useState('');
  const [newSummary, setNewSummary] = useState('');
  const [newPinned, setNewPinned] = useState(true);

  const loadBrain = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.getAgentBrain({
        device_key: deviceFilter || undefined,
        category: categoryFilter || undefined,
        status: statusFilter,
        q: searchQ || undefined
      });
      setCards(res.cards || []);
      setMemories(res.memories || []);
    } catch (err) {
      showError(err, 'Loading Agent Brain');
    } finally {
      setLoading(false);
    }
  }, [deviceFilter, categoryFilter, statusFilter, searchQ, showError]);

  useEffect(() => {
    loadBrain();
  }, [loadBrain]);

  const handleTogglePin = async (m: AgentMemoryItem) => {
    try {
      await api.updateBrainMemory(m.id, { pinned: !m.pinned });
      await loadBrain();
    } catch (err) {
      showError(err, 'Updating Pin');
    }
  };

  const handleSaveEdit = async (id: number) => {
    try {
      await api.updateBrainMemory(id, { summary: editText });
      setEditingId(null);
      await loadBrain();
    } catch (err) {
      showError(err, 'Editing Memory');
    }
  };

  const handleArchive = async (m: AgentMemoryItem) => {
    try {
      await api.updateBrainMemory(m.id, { status: m.status === 'archived' ? 'active' : 'archived' });
      await loadBrain();
    } catch (err) {
      showError(err, 'Archiving Memory');
    }
  };

  const handleDelete = async (m: AgentMemoryItem) => {
    const ok = await confirm({ title: 'Delete Brain Memory', message: `Delete memory '${m.entity_key}' permanently?` });
    if (!ok) return;
    try {
      await api.deleteBrainMemory(m.id);
      await loadBrain();
    } catch (err) {
      showError(err, 'Deleting Memory');
    }
  };

  const handleCompact = async (devKey: string) => {
    setCompacting(true);
    try {
      await api.compactAgentBrain(devKey, true);
      await loadBrain();
    } catch (err) {
      showError(err, 'Compacting Agent Brain');
    } finally {
      setCompacting(false);
    }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newEntity.trim() || !newSummary.trim()) return;
    try {
      await api.createBrainMemory({
        device_key: newDevice.trim() || 'Android Device',
        category: newCategory,
        entity_key: newEntity.trim(),
        summary: newSummary.trim(),
        pinned: newPinned
      });
      setNewEntity('');
      setNewSummary('');
      setShowAdd(false);
      await loadBrain();
    } catch (err) {
      showError(err, 'Adding Brain Memory');
    }
  };

  return (
    <div className="space-y-4">
      {/* Tier-1 Core Device Cards */}
      <div className="grid grid-cols-1 gap-3">
        {cards.length === 0 ? (
          <Card className="p-4 text-sm text-slate-400">
            No Core Device Card built yet. Run an Interactive Investigation or add a memory below to initialize the Agent Brain.
          </Card>
        ) : (
          cards.map((c) => (
            <Card key={c.device_key} className="p-4 space-y-2 border-amber-500/20">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Brain className="w-5 h-5 text-amber-400" />
                  <span className="font-semibold text-slate-100">Tier-1 Core Device Card: {c.device_key}</span>
                  <span className="text-xs px-2 py-0.5 rounded bg-amber-500/10 text-amber-300 border border-amber-500/20">
                    {c.token_estimate} / 450 tokens · {c.active_memory_count} active{c.updated_at ? ` · Updated ${formatFriendlyTimestamp(c.updated_at)}` : ''}
                  </span>
                </div>
                <Button variant="outline" size="sm" onClick={() => handleCompact(c.device_key)} disabled={compacting}>
                  <Minimize2 className="w-3.5 h-3.5 mr-1" />
                  {compacting ? 'Compacting...' : 'Optimize & Compact Brain'}
                </Button>
              </div>
              <pre className="text-xs text-slate-300 bg-slate-950/80 p-3 rounded-lg border border-slate-800 whitespace-pre-wrap">
                {c.card_markdown}
              </pre>
            </Card>
          ))
        )}
      </div>

      {/* Tier-2 Explorer Controls */}
      <Card className="p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2.5" />
              <Input
                value={searchQ}
                onChange={(e) => setSearchQ(e.target.value)}
                placeholder="Search entity or summary..."
                className="pl-8 w-56 text-xs"
              />
            </div>
            <select
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
              className="bg-slate-900 text-slate-200 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs"
            >
              <option value="">All Categories</option>
              {Object.entries(CATEGORY_LABELS).map(([k, lbl]) => (
                <option key={k} value={k}>{lbl}</option>
              ))}
            </select>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="bg-slate-900 text-slate-200 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs"
            >
              <option value="active">Active</option>
              <option value="archived">Archived</option>
              <option value="all">All</option>
            </select>
            {deviceFilter && (
              <Button variant="outline" size="sm" onClick={() => setDeviceFilter('')}>
                Clear Device Filter ({deviceFilter})
              </Button>
            )}
          </div>
          <Button variant="primary" size="sm" onClick={() => setShowAdd((v) => !v)}>
            <Plus className="w-3.5 h-3.5 mr-1" />
            Add Memory
          </Button>
        </div>

        {showAdd && (
          <form onSubmit={handleCreate} className="p-3 rounded-lg bg-slate-900/80 border border-slate-800 grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            <Input value={newDevice} onChange={(e) => setNewDevice(e.target.value)} placeholder="Device Key (e.g. Google Blazer)" />
            <select
              value={newCategory}
              onChange={(e) => setNewCategory(e.target.value)}
              className="bg-slate-950 text-slate-200 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs"
            >
              {Object.entries(CATEGORY_LABELS).map(([k, lbl]) => (
                <option key={k} value={k}>{lbl}</option>
              ))}
            </select>
            <Input value={newEntity} onChange={(e) => setNewEntity(e.target.value)} placeholder="Entity Key (e.g. pkg:online.hatala.whereami)" />
            <Input value={newSummary} onChange={(e) => setNewSummary(e.target.value)} placeholder="Concise summary..." />
            <div className="sm:col-span-2 flex items-center justify-between">
              <label className="flex items-center gap-2 text-xs text-slate-300">
                <input type="checkbox" checked={newPinned} onChange={(e) => setNewPinned(e.target.checked)} />
                Pin to Tier-1 Core Device Card
              </label>
              <div className="flex gap-2">
                <Button variant="outline" size="sm" type="button" onClick={() => setShowAdd(false)}>Cancel</Button>
                <Button variant="primary" size="sm" type="submit">Save Memory</Button>
              </div>
            </div>
          </form>
        )}

        {/* Memory List */}
        {loading ? (
          <div className="text-xs text-slate-400 py-6 text-center">Loading Agent Brain...</div>
        ) : memories.length === 0 ? (
          <div className="text-xs text-slate-500 py-6 text-center">No matching Brain memories found.</div>
        ) : (
          <div className="space-y-2">
            {memories.map((m) => (
              <div key={m.id} className="p-3 rounded-lg bg-slate-900/60 border border-slate-800 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                <div className="space-y-1 min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                    <span className="px-2 py-0.5 rounded bg-indigo-500/15 text-indigo-300 border border-indigo-500/30">
                      {CATEGORY_LABELS[m.category] || m.category}
                    </span>
                    <span className="font-mono text-slate-300">{m.entity_key}</span>
                    <span className="text-slate-500">· {m.occurrence_count}x · {m.device_key}</span>
                    {m.last_seen_report_id && <span className="text-slate-500">· R#{m.last_seen_report_id}</span>}
                    {(m.updated_at || m.created_at) && (
                      <span
                        className="text-slate-500"
                        title={`Created: ${m.created_at || '?'} | Updated: ${m.updated_at || '?'}`}
                      >
                        · {formatFriendlyTimestamp(m.updated_at || m.created_at)}
                      </span>
                    )}
                    {m.status === 'archived' && <span className="text-amber-400">· Archived</span>}
                  </div>
                  {editingId === m.id ? (
                    <div className="flex items-center gap-1.5 mt-1">
                      <Input value={editText} onChange={(e) => setEditText(e.target.value)} className="text-xs flex-1" />
                      <button onClick={() => handleSaveEdit(m.id)} className="p-1 text-emerald-400 hover:text-emerald-300"><Check className="w-4 h-4" /></button>
                      <button onClick={() => setEditingId(null)} className="p-1 text-slate-400 hover:text-slate-200"><X className="w-4 h-4" /></button>
                    </div>
                  ) : (
                    <p className="text-xs text-slate-200">{m.summary}</p>
                  )}
                </div>

                <div className="flex items-center gap-1 shrink-0">
                  <button
                    onClick={() => handleTogglePin(m)}
                    className={`p-1.5 rounded hover:bg-slate-800 ${m.pinned ? 'text-amber-400' : 'text-slate-500'}`}
                    title={m.pinned ? 'Unpin from Tier-1' : 'Pin to Tier-1'}
                  >
                    {m.pinned ? <Pin className="w-3.5 h-3.5" /> : <PinOff className="w-3.5 h-3.5" />}
                  </button>
                  <button
                    onClick={() => { setEditingId(m.id); setEditText(m.summary); }}
                    className="p-1.5 rounded text-slate-400 hover:text-slate-200 hover:bg-slate-800"
                    title="Edit Summary"
                  >
                    <Edit3 className="w-3.5 h-3.5" />
                  </button>
                  <button
                    onClick={() => handleArchive(m)}
                    className="p-1.5 rounded text-slate-400 hover:text-amber-300 hover:bg-slate-800"
                    title={m.status === 'archived' ? 'Restore to Active' : 'Archive'}
                  >
                    <Archive className="w-3.5 h-3.5" />
                  </button>
                  <button
                    onClick={() => handleDelete(m)}
                    className="p-1.5 rounded text-slate-400 hover:text-red-400 hover:bg-slate-800"
                    title="Delete Permanently"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
};
