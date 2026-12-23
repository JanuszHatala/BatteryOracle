import React from 'react';
import { Button } from '../ui/Button';
import {
  Zap,
  Upload,
  Settings as SettingsIcon,
  GitCompare,
  Columns,
  Rows,
  ExternalLink,
  FileText,
  Smartphone,
  FlaskConical,
  Coins,
  Bot,
  Globe,
  Sun,
  Moon,
  PanelLeftOpen,
  LogOut,
  Shield,
  User
} from 'lucide-react';
import { Settings, DeviceItem, AuthMeResponse } from '../../types/api';
import { Select } from '../ui/Select';
import { useTheme } from '../ui/ThemeContext';

export type ChatLayoutMode = 'split' | 'stacked' | 'floating' | 'hidden';
export type WorkspaceViewMode = 'single' | 'compare' | 'profile' | 'master' | 'accounting';

interface HeaderProps {
  settings: Settings | null;
  authUser?: AuthMeResponse | null;
  devices?: DeviceItem[];
  activeDeviceKey?: string;
  onSelectDevice?: (deviceKey: string) => void;
  onOpenUpload: () => void;
  onOpenSettings: () => void;
  workspaceView: WorkspaceViewMode;
  onSelectWorkspaceView: (view: WorkspaceViewMode) => void;
  selectedCount: number;
  chatLayout: ChatLayoutMode;
  onSelectChatLayout: (mode: ChatLayoutMode) => void;
  showSidebarToggle?: boolean;
  sidebarOpen?: boolean;
  onToggleSidebar?: () => void;
  isCompactViewport?: boolean;
}

const WORKSPACE_TABS: { id: WorkspaceViewMode; label: string; shortLabel: string; icon: React.ReactNode }[] = [
  { id: 'single', label: 'Single Report', shortLabel: 'Single', icon: <FileText className="w-3.5 h-3.5" /> },
  { id: 'compare', label: 'Merged & Compare', shortLabel: 'Compare', icon: <GitCompare className="w-3.5 h-3.5" /> },
  { id: 'profile', label: 'Device Profile & Audit', shortLabel: 'Profiles', icon: <Smartphone className="w-3.5 h-3.5" /> },
  { id: 'master', label: 'Master Synthesis', shortLabel: 'Synthesis', icon: <FlaskConical className="w-3.5 h-3.5" /> },
  { id: 'accounting', label: 'Token & Cost Accounting', shortLabel: 'Accounting', icon: <Coins className="w-3.5 h-3.5" /> }
];

export const Header: React.FC<HeaderProps> = ({
  settings,
  authUser = null,
  devices = [],
  activeDeviceKey = '',
  onSelectDevice,
  onOpenUpload,
  onOpenSettings,
  workspaceView,
  onSelectWorkspaceView,
  selectedCount,
  chatLayout,
  onSelectChatLayout,
  showSidebarToggle = false,
  sidebarOpen = false,
  onToggleSidebar,
  isCompactViewport = false
}) => {
  const { theme, toggleTheme } = useTheme();
  return (
    <header className="min-h-14 py-2 border-b border-slate-800 bg-slate-900/90 backdrop-blur-md px-3 sm:px-4 flex flex-wrap items-center justify-between gap-2 shrink-0 select-none z-20">
      {/* Left: Mobile Sidebar Toggle + Brand Logo */}
      <div className="order-1 flex items-center gap-2 shrink-0">
        {showSidebarToggle && onToggleSidebar && (
          <button
            type="button"
            onClick={onToggleSidebar}
            title={sidebarOpen ? 'Hide reports drawer' : 'Show reports drawer'}
            aria-label={sidebarOpen ? 'Hide reports drawer' : 'Show reports drawer'}
            className="lg:hidden p-1.5 rounded-lg bg-slate-950 border border-slate-800 text-slate-300 hover:text-emerald-300 hover:border-emerald-500/40 transition-colors cursor-pointer"
          >
            <PanelLeftOpen className="w-4 h-4" />
          </button>
        )}
        <div className="w-8 h-8 rounded-lg bg-emerald-500/10 border border-emerald-500/30 flex items-center justify-center text-emerald-400 shadow-sm shadow-emerald-950 shrink-0">
          <Zap className="w-4 h-4" />
        </div>
        <div
          title={`BatteryOracle v${__APP_VERSION__}`}
          className="flex items-center gap-1.5"
        >
          <span className="font-bold text-slate-100 text-sm tracking-tight hidden sm:inline">BatteryOracle</span>
          <span className="text-[10px] uppercase font-semibold px-1.5 py-0.5 rounded bg-emerald-950 text-emerald-400 border border-emerald-800/60">{__APP_VERSION__}</span>
        </div>
      </div>

      {/* Center (xl) / Second Row (<xl): 5-Mode Workspace View Switcher */}
      <div className="order-3 w-full xl:order-2 xl:w-auto flex items-center justify-center min-w-0">
        <div className="w-full xl:w-auto overflow-x-auto flex items-center justify-between sm:justify-center bg-slate-950/90 border border-slate-800 rounded-xl p-0.5 sm:p-1 gap-0.5 sm:gap-1">
          {WORKSPACE_TABS.map((tab) => {
            const isActive = workspaceView === tab.id;
            return (
              <button
                key={tab.id}
                onClick={() => onSelectWorkspaceView(tab.id)}
                className={`px-2 sm:px-2.5 py-1.5 rounded-lg text-xs font-medium transition-all flex items-center justify-center gap-1.5 whitespace-nowrap cursor-pointer shrink-0 flex-1 sm:flex-initial ${
                  isActive
                    ? 'bg-emerald-600/20 text-emerald-300 border border-emerald-500/40 shadow-sm'
                    : 'text-slate-400 hover:text-slate-200 hover:bg-slate-900 border border-transparent'
                }`}
                title={tab.label}
              >
                {tab.icon}
                <span className="hidden 2xl:inline">{tab.label}</span>
                <span className="2xl:hidden hidden sm:inline">{tab.shortLabel}</span>
                {tab.id === 'compare' && selectedCount > 0 && (
                  <span className="px-1.5 py-0.2 rounded-full text-[10px] bg-emerald-500/30 text-emerald-200 font-bold">
                    {selectedCount}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      </div>

      {/* Right: Device Selector + Engine Status Pill + Chat Layout + Upload + Settings */}
      <div className="order-2 xl:order-3 flex items-center gap-1.5 sm:gap-2 shrink-0">
        {devices.length > 0 && onSelectDevice && (() => {
          const currentDev = devices.find((d) => d.device_key === activeDeviceKey) || devices[0];
          const devTitle = currentDev
            ? `Active Device: ${currentDev.display_name} (${currentDev.report_count} reports) — isolated Advisor, Brain & experiments`
            : 'Active Android device (isolated reports, Advisor, Brain & experiments)';
          return (
            <div className="flex items-center gap-1 bg-slate-950 border border-slate-800 rounded-lg px-1.5 py-0.5 shrink-0" title={devTitle}>
              <Smartphone className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
              <Select
                value={activeDeviceKey || devices[0]?.device_key || ''}
                onChange={(val) => onSelectDevice(val)}
                options={devices.map((d) => ({
                  value: d.device_key,
                  label: `${d.display_name} (${d.report_count})`
                }))}
                className="border-0 bg-transparent text-xs font-medium text-slate-200 py-0.5 pl-1 pr-5 min-w-[96px] max-w-[140px] sm:max-w-[175px]"
              />
            </div>
          );
        })()}
        {settings && (
          <button
            onClick={onOpenSettings}
            title={`LLM Provider: ${settings.active_llm_provider}\nModel: ${settings.active_llm_model}\nTimezone: ${settings.device_timezone}`}
            className="hidden 2xl:flex items-center gap-1.5 px-2 py-1 rounded-lg bg-slate-950 border border-slate-800 hover:border-indigo-500/50 text-xs transition-colors cursor-pointer min-w-0"
          >
            <span className="flex items-center gap-1 text-indigo-300 font-medium min-w-0">
              <Bot className="w-3.5 h-3.5 text-indigo-400 shrink-0" />
              <span>{settings.active_llm_provider}:</span>
              <code className="font-mono text-[11px] text-emerald-400 bg-slate-900 px-1 py-0.5 rounded truncate max-w-[160px]">
                {settings.active_llm_model}
              </code>
            </span>
            <span className="text-slate-600">•</span>
            <span className="flex items-center gap-1 text-slate-300 font-mono text-[11px] shrink-0">
              <Globe className="w-3 h-3 text-sky-400" />
              {settings.device_timezone}
            </span>
          </button>
        )}

        {/* 3-State Agent Layout Switcher (Desktop) or Compact Toggle (<1024px) */}
        {workspaceView === 'single' && (
          isCompactViewport ? (
            <button
              type="button"
              onClick={() => onSelectChatLayout(chatLayout === 'hidden' ? 'stacked' : 'hidden')}
              className={`px-2 py-1.5 rounded-lg border text-xs font-medium flex items-center gap-1 cursor-pointer shrink-0 transition-colors ${
                chatLayout !== 'hidden'
                  ? 'bg-indigo-600/25 border-indigo-500/50 text-indigo-200'
                  : 'bg-slate-950 border-slate-800 text-slate-300 hover:border-indigo-500/40'
              }`}
              title={chatLayout === 'hidden' ? 'Show Device Advisor' : 'Hide Device Advisor'}
            >
              <Bot className="w-3.5 h-3.5 text-indigo-400" />
              <span className="hidden sm:inline">Advisor</span>
            </button>
          ) : (
            <div className="hidden lg:flex items-center bg-slate-950 border border-slate-800 rounded-lg p-0.5 text-xs shrink-0">
              <button
                onClick={() => onSelectChatLayout('split')}
                className={`p-1.5 rounded transition-colors flex items-center gap-1 cursor-pointer ${
                  chatLayout === 'split' ? 'bg-indigo-600/30 text-indigo-300' : 'text-slate-400 hover:text-slate-200'
                }`}
                title="Advisor Side-by-Side"
              >
                <Columns className="w-3.5 h-3.5" />
              </button>

              <button
                onClick={() => onSelectChatLayout('stacked')}
                className={`p-1.5 rounded transition-colors flex items-center gap-1 cursor-pointer ${
                  chatLayout === 'stacked' ? 'bg-indigo-600/30 text-indigo-300' : 'text-slate-400 hover:text-slate-200'
                }`}
                title="Advisor Stacked"
              >
                <Rows className="w-3.5 h-3.5" />
              </button>

              <button
                onClick={() => onSelectChatLayout('floating')}
                className={`p-1.5 rounded transition-colors flex items-center gap-1 cursor-pointer ${
                  chatLayout === 'floating' ? 'bg-indigo-600/30 text-indigo-300' : 'text-slate-400 hover:text-slate-200'
                }`}
                title="Advisor Floating Window"
              >
                <ExternalLink className="w-3.5 h-3.5" />
              </button>

              {chatLayout === 'hidden' && (
                <button
                  onClick={() => onSelectChatLayout('split')}
                  className="px-2 py-1 rounded bg-indigo-600/20 hover:bg-indigo-600/30 text-indigo-300 text-[11px] font-medium flex items-center gap-1 cursor-pointer ml-0.5"
                  title="Show Device Advisor"
                >
                  <Bot className="w-3 h-3" />
                  <span className="hidden md:inline">Advisor</span>
                </button>
              )}
            </div>
          )
        )}

        <Button
          variant="primary"
          size="sm"
          onClick={onOpenUpload}
          title="Upload Android Bugreport"
          className="text-xs bg-emerald-600 hover:bg-emerald-500 px-2 sm:px-2.5 shrink-0"
        >
          <Upload className="w-3.5 h-3.5" />
          <span className="hidden sm:inline">Upload</span>
        </Button>

        <Button
          variant="secondary"
          size="sm"
          onClick={toggleTheme}
          className="text-xs px-2 shrink-0"
          title={theme === 'dark' ? 'Switch to Light Mode' : 'Switch to Dark Mode'}
          aria-label={theme === 'dark' ? 'Switch to Light Mode' : 'Switch to Dark Mode'}
        >
          {theme === 'dark' ? (
            <Sun className="w-3.5 h-3.5 text-amber-400" />
          ) : (
            <Moon className="w-3.5 h-3.5 text-indigo-400" />
          )}
        </Button>

        {authUser?.auth_source === 'cloudflare_jwt' && (
          <div
            className="hidden sm:flex items-center gap-1.5 px-2 py-1 rounded-lg bg-slate-950 border border-slate-800 text-[11px] text-slate-300 shrink-0"
            title={`Signed in via Cloudflare Access (${authUser.role})`}
          >
            {authUser.role === 'admin' ? (
              <Shield className="w-3 h-3 text-emerald-400 shrink-0" />
            ) : (
              <User className="w-3 h-3 text-sky-400 shrink-0" />
            )}
            <span className="max-w-[140px] truncate hidden md:inline">{authUser.email || 'Authenticated'}</span>
            <span
              className={`px-1 py-0.5 rounded text-[9px] uppercase font-semibold border ${
                authUser.role === 'admin'
                  ? 'bg-emerald-950/60 text-emerald-300 border-emerald-800/60'
                  : 'bg-sky-950/60 text-sky-300 border-sky-800/60'
              }`}
            >
              {authUser.role === 'admin' ? 'Admin' : 'User'}
            </span>
            <a
              href={authUser.logout_url || '/cdn-cgi/access/logout'}
              className="ml-0.5 p-0.5 rounded text-slate-400 hover:text-rose-300 hover:bg-slate-800 transition-colors"
              title="Sign out of Cloudflare Access"
              aria-label="Sign out of Cloudflare Access"
            >
              <LogOut className="w-3 h-3" />
            </a>
          </div>
        )}

        {authUser?.auth_source === 'lan_bypass' && (
          <span
            className="hidden sm:inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-slate-950 border border-slate-800 text-[10px] font-semibold uppercase text-slate-400 shrink-0"
            title="Direct LAN access (Cloudflare Access bypassed)"
          >
            LAN
          </span>
        )}

        {(!authUser || authUser.role === 'admin') && (
          <Button
            variant="secondary"
            size="sm"
            onClick={onOpenSettings}
            className="text-xs px-2 sm:px-2.5 shrink-0"
            title="Configure LLM & Prompts Studio"
          >
            <SettingsIcon className="w-3.5 h-3.5 text-indigo-400" />
            <span className="hidden 2xl:inline">LLM & Prompts</span>
          </Button>
        )}
      </div>
    </header>
  );
};
