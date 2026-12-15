import React, { useState, useEffect, useCallback } from 'react';
import { api } from '../../api/client';
import { AgentMemoryItem, DeviceBrainCard } from '../../types/api';
import { Card } from '../ui/Card';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { Select } from '../ui/Select';
import { useDialog } from '../ui/DialogContext';
import { useTimezone } from '../ui/TimezoneContext';
import { Brain, Pin, PinOff, Trash2, Edit3, Check, X, Minimize2, Plus, Search, Archive, ShieldCheck } from 'lucide-react';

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

export const AgentBrainPanel: React.FC<AgentBrainPanelProps> = ({ initialDeviceKey }) => {
  const { showError, confirm } = useDialog();
  const { formatDateTime } = useTimezone();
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
  const [newDevice, setNewDevice] = useState(initialDeviceKey || '');
  const [newCategory, setNewCategory] = useState('user_preference');
  const [newEntity, setNewEntity] = useState('');
  const [newSummary, setNewSummary] = useState('');
  const [newPinned, setNewPinned] = useState(true);

  const [knownPackages, setKnownPackages] = useState<Array<{ package: string; friendly: string; is_protected: boolean }>>([]);
  const [selectedProtectPkg, setSelectedProtectPkg] = useState<string>('');
  const [customProtectPkg, setCustomProtectPkg] = useState<string>('');
  const [protectReason, setProtectReason] = useState<string>('Keep unrestricted & monitored per user preference (do not restrict background execution or wakelocks)');
  const [savingProtect, setSavingProtect] = useState(false);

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

  const activeProtectDevice = deviceFilter || initialDeviceKey || cards[0]?.device_key || '';

  const loadKnownPackages = useCallback(async () => {
    if (!activeProtectDevice) return;
    try {
      const res = await api.getDeviceKnownPackages(activeProtectDevice);
      setKnownPackages(res.packages || []);
    } catch {
      // ignore non-fatal package lookup error
    }
  }, [activeProtectDevice]);

  useEffect(() => {
    loadKnownPackages();
  }, [loadKnownPackages]);

  const handleWhitelistApp = async (e: React.FormEvent) => {
    e.preventDefault();
    const pkg = (selectedProtectPkg || customProtectPkg).trim();
    if (!pkg || !activeProtectDevice) return;
    setSavingProtect(true);
    try {
      await api.createBrainMemory({
        device_key: activeProtectDevice,
        category: 'monitoring_rule',
        entity_key: pkg.startsWith('pkg:') ? pkg : `pkg:${pkg}`,
        summary: protectReason.trim() || 'Keep unrestricted & monitored per user preference (do not restrict background execution or wakelocks)',
        pinned: true
      });
      setSelectedProtectPkg('');
      setCustomProtectPkg('');
      await Promise.all([loadBrain(), loadKnownPackages()]);
    } catch (err) {
      showError(err, 'Whitelisting App');
    } finally {
      setSavingProtect(false);
    }
  };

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
      {/* Protected / Whitelisted Apps Card */}
      {(() => {
        const protectedRules = memories.filter(
          (m) => m.category === 'monitoring_rule' && m.status === 'active' && m.entity_key.startsWith('pkg:')
        );
        const availablePkgs = knownPackages.filter((p) => !p.is_protected);
        return (
          <Card className="p-4 space-y-3 border-emerald-500/25 bg-emerald-950/10">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <ShieldCheck className="w-5 h-5 text-emerald-400 shrink-0" />
                <div>
                  <div className="font-semibold text-slate-100 text-sm">
                    Protected / Whitelisted Apps {activeProtectDevice ? `(${activeProtectDevice})` : ''}
                  </div>
                  <div className="text-xs text-slate-400">
                    Whitelisted apps are never recommended for restriction across One-Shot reports, Device Advisor, and Live ADB execution.
                  </div>
                </div>
              </div>
              <span className="text-[11px] px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 font-medium">
                {protectedRules.length} protected
              </span>
            </div>

            {protectedRules.length > 0 ? (
              <div className="flex flex-wrap gap-2">
                {protectedRules.map((rule) => {
                  const pkgName = rule.entity_key.replace(/^pkg:/, '');
                  const matchPkg = knownPackages.find((k) => k.package === pkgName);
                  const displayLabel = matchPkg && matchPkg.friendly !== pkgName ? `${matchPkg.friendly} (${pkgName})` : pkgName;
                  return (
                    <div
                      key={rule.id}
                      title={rule.summary}
                      className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-900/90 border border-emerald-500/30 text-xs text-slate-200"
                    >
                      <ShieldCheck className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                      <span className="font-medium">{displayLabel}</span>
                      <button
                        type="button"
                        onClick={() => handleDelete(rule)}
                        title={`Remove ${pkgName} from protected whitelist`}
                        className="ml-1 text-slate-400 hover:text-rose-400 transition cursor-pointer"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="text-xs text-slate-400">
                No apps whitelisted yet. Pick an app below to protect it from restriction recommendations.
              </div>
            )}

            <form onSubmit={handleWhitelistApp} className="grid grid-cols-1 md:grid-cols-12 gap-2 pt-1">
              <div className="md:col-span-4">
                <Select
                  size="sm"
                  searchable={true}
                  value={selectedProtectPkg}
                  onChange={(val) => {
                    setSelectedProtectPkg(val);
                    if (val) setCustomProtectPkg('');
                  }}
                  options={[
                    { value: '', label: availablePkgs.length > 0 ? 'Select known app from bugreports...' : 'No known apps loaded...' },
                    ...availablePkgs.map((p) => ({
                      value: p.package,
                      label: p.friendly !== p.package ? `${p.friendly} (${p.package})` : p.package
                    }))
                  ]}
                  aria-label="Select known app to whitelist"
                />
              </div>
              <div className="md:col-span-3">
                <Input
                  value={customProtectPkg}
                  onChange={(e) => {
                    setCustomProtectPkg(e.target.value);
                    if (e.target.value) setSelectedProtectPkg('');
                  }}
                  placeholder="Or package name (e.g. com.example.app)"
                  className="text-xs h-8"
                />
              </div>
              <div className="md:col-span-3">
                <Input
                  value={protectReason}
                  onChange={(e) => setProtectReason(e.target.value)}
                  placeholder="Protection note..."
                  className="text-xs h-8"
                />
              </div>
              <div className="md:col-span-2">
                <Button
                  type="submit"
                  variant="primary"
                  size="sm"
                  disabled={savingProtect || !activeProtectDevice || !(selectedProtectPkg || customProtectPkg).trim()}
                  className="w-full h-8 bg-emerald-600 hover:bg-emerald-500"
                >
                  <Plus className="w-3.5 h-3.5 mr-1" />
                  {savingProtect ? 'Adding...' : 'Whitelist App'}
                </Button>
              </div>
            </form>
          </Card>
        );
      })()}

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
                    {c.token_estimate} / 450 tokens · {c.active_memory_count} active{c.updated_at ? ` · Updated ${formatDateTime(c.updated_at)}` : ''}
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
            <Select
              size="sm"
              searchable={false}
              value={categoryFilter}
              onChange={(val) => setCategoryFilter(val)}
              options={[
                { value: '', label: 'All Categories' },
                ...Object.entries(CATEGORY_LABELS).map(([k, lbl]) => ({ value: k, label: lbl })),
              ]}
              className="w-48"
              aria-label="Filter by category"
            />
            <Select
              size="sm"
              searchable={false}
              value={statusFilter}
              onChange={(val) => setStatusFilter(val)}
              options={[
                { value: 'active', label: 'Active' },
                { value: 'archived', label: 'Archived' },
                { value: 'all', label: 'All' },
              ]}
              className="w-28"
              aria-label="Filter by status"
            />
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
            <div className="sm:col-span-2 flex items-center justify-between pb-1 border-b border-slate-800/80">
              <span className="text-xs font-semibold text-slate-200">Add Agent Memory</span>
              <button
                type="button"
                onClick={() => setShowAdd(false)}
                aria-label="Close panel"
                title="Close panel"
                className="p-1 text-slate-400 hover:text-slate-200 rounded hover:bg-slate-800 cursor-pointer"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
            <Input value={newDevice} onChange={(e) => setNewDevice(e.target.value)} placeholder="Device Key (e.g. Manufacturer Model)" />
            <Select
              size="sm"
              searchable={false}
              value={newCategory}
              onChange={(val) => setNewCategory(val)}
              options={Object.entries(CATEGORY_LABELS).map(([k, lbl]) => ({ value: k, label: lbl }))}
              aria-label="New memory category"
            />
            <Input value={newEntity} onChange={(e) => setNewEntity(e.target.value)} placeholder="Entity Key (e.g. pkg:com.example.app)" />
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
                        title={`Created: ${m.created_at ? formatDateTime(m.created_at, { includeYear: true }) : '?'} | Updated: ${m.updated_at ? formatDateTime(m.updated_at, { includeYear: true }) : '?'}`}
                      >
                        · {formatDateTime(m.updated_at || m.created_at)}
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
