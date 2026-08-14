import { useEffect, useState } from "react";
import {
  LayoutDashboard, ListChecks, SlidersHorizontal, Boxes, UserCheck, Target,
  FileClock, AlertTriangle, Search, ChevronRight, Layers, Webhook,
  Building2, Receipt, LogOut, Activity, Shield, ShieldAlert, ArrowLeftRight,
} from "lucide-react";
import { Logo } from "./Logo";
import { api, token } from "@/lib/api";
import { cn } from "@/lib/utils";

// Navegação em sidebar, agrupada por intenção: o que se olha todo dia vs. o que se configura.
const GRUPOS = [
  {
    titulo: "Operação",
    itens: [
      { id: "", label: "Visão geral", icon: LayoutDashboard },
      { id: "resultados", label: "Resultados", icon: ListChecks },
      { id: "revisao", label: "Revisão", icon: UserCheck, badge: true },
      { id: "auditoria", label: "Auditoria", icon: FileClock },
      { id: "log-yuv", label: "Log YUV", icon: ShieldAlert },
    ],
  },
  {
    titulo: "Configuração",
    itens: [
      { id: "regras", label: "Regras", icon: SlidersHorizontal },
      { id: "grupos", label: "Grupos", icon: Layers },
      { id: "automacoes", label: "Automações", icon: Webhook },
      { id: "modelos", label: "Modelos", icon: Boxes },
      { id: "integracao", label: "Integração", icon: ArrowLeftRight },
      { id: "qualidade", label: "Qualidade", icon: Target },
    ],
  },
  {
    titulo: "Empresa",
    itens: [
      { id: "empresa", label: "Empresa & YUV", icon: Building2 },
      { id: "faturamento", label: "Faturamento", icon: Receipt },
      { id: "monitoramento", label: "Monitoramento", icon: Activity },
    ],
  },
];

const CRUMB: Record<string, string> = {
  "": "Visão geral",
  resultados: "Resultados",
  caso: "Detalhe do caso",
  revisao: "Revisão humana",
  regras: "Regras de negócio",
  grupos: "Grupos de detecção",
  automacoes: "Automações",
  modelos: "Modelos de IA",
  integracao: "Integração & API",
  qualidade: "Qualidade & custo",
  auditoria: "Auditoria",
  "log-yuv": "Log YUV — recusados & ignorados",
  empresa: "Empresa & conexão YUV",
  faturamento: "Faturamento",
  monitoramento: "Monitoramento",
  admin: "Administração da plataforma",
};

export function AppShell({ view, children }: { view: string; children: React.ReactNode }) {
  const [tenant, setTenant] = useState<string>("");
  const [usuario, setUsuario] = useState<string>("");
  const [role, setRole] = useState<string>("");
  const [simulado, setSimulado] = useState(false);
  const [pend, setPend] = useState(0);

  useEffect(() => {
    api.me().then((m) => { setTenant(m.nome); setUsuario(m.usuario?.email || ""); setRole(m.usuario?.role || ""); })
      .catch(() => setTenant("sem acesso"));
    const load = () => {
      api.modelos()
        .then((m) => setSimulado(String(m.em_uso_runtime).includes("simulado")))
        .catch(() => {});
      api.revisao().then((r) => setPend(r.length)).catch(() => {});
    };
    load();
    const t = setInterval(load, 10000);
    return () => clearInterval(t);
  }, []);

  const sigla = (tenant || "DV").split(" ").map((p) => p[0]).slice(0, 2).join("").toUpperCase();

  return (
    <div className="flex min-h-screen bg-background">
      <aside className="sticky top-0 flex h-screen w-[252px] shrink-0 flex-col border-r border-border bg-[hsl(var(--sidebar))]">
        <a href="#" className="flex items-center border-b border-border px-4 py-4">
          <Logo />
        </a>

        <nav className="flex flex-1 flex-col gap-5 overflow-y-auto p-3">
          {[...GRUPOS, ...(role === "superadmin"
            ? [{ titulo: "Plataforma", itens: [{ id: "admin", label: "Administração", icon: Shield }] }]
            : [])].map((g: any) => (
            <div key={g.titulo} className="flex flex-col gap-0.5">
              <div className="px-2.5 pb-1.5 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground/70">
                {g.titulo}
              </div>
              {g.itens.map((n: any) => {
                const active = view === n.id;
                const Icon = n.icon;
                return (
                  <a
                    key={n.id}
                    href={"#" + n.id}
                    className={cn(
                      "flex min-h-[38px] items-center gap-2.5 rounded-md px-2.5 text-sm transition-colors",
                      active
                        ? "bg-secondary font-semibold text-foreground"
                        : "text-muted-foreground hover:bg-secondary/70 hover:text-foreground"
                    )}
                  >
                    <Icon className="h-[17px] w-[17px] shrink-0" />
                    <span className="flex-1">{n.label}</span>
                    {n.badge && pend > 0 && (
                      <span className="rounded border border-warning/25 bg-warning/10 px-1.5 py-px font-mono text-[11px] text-warning">
                        {pend}
                      </span>
                    )}
                  </a>
                );
              })}
            </div>
          ))}
        </nav>

        <div className="flex items-center gap-2.5 border-t border-border px-4 py-3.5">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-primary/10 text-[13px] font-semibold text-primary">
            {sigla}
          </div>
          <div className="min-w-0 flex-1">
            <div className="truncate text-[13px] font-medium">{tenant || "carregando…"}</div>
            <div className="truncate font-mono text-[11px] text-muted-foreground">{usuario || "empresa"}</div>
          </div>
          <button
            title="Sair"
            onClick={() => { token.clear(); location.reload(); }}
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground"
          >
            <LogOut className="h-[17px] w-[17px]" />
          </button>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-[60px] items-center gap-4 border-b border-border bg-background/85 px-8 backdrop-blur">
          <div className="flex min-w-0 flex-1 items-center gap-2 text-[13px] text-muted-foreground">
            <span>Portal</span>
            <ChevronRight className="h-3.5 w-3.5 text-border" />
            <span className="font-medium text-foreground">{CRUMB[view] ?? "Portal"}</span>
          </div>
          <label className="hidden h-9 w-[280px] items-center gap-2 rounded-lg border border-border px-3 md:flex">
            <Search className="h-4 w-4 shrink-0 text-muted-foreground/70" />
            <input
              className="w-full bg-transparent text-sm outline-none placeholder:text-muted-foreground/70"
              placeholder="Placa, IMEI ou motorista"
            />
          </label>
          <div className="hidden items-center gap-1.5 rounded-md border border-success/25 bg-success/10 px-2.5 py-1.5 lg:flex">
            <span className="h-[7px] w-[7px] rounded-full bg-success" />
            <span className="font-mono text-[11px] text-success">ingestão ativa</span>
          </div>
        </header>

        <main className="flex-1 p-8">
          <div className="mx-auto max-w-[1240px] animate-fade-up">
            {simulado && (
              <div className="mb-6 flex items-start gap-3 rounded-lg border border-warning/30 bg-warning/[0.07] p-4">
                <AlertTriangle className="mt-0.5 h-[19px] w-[19px] shrink-0 text-warning" />
                <div>
                  <div className="text-sm font-semibold text-warning">Sem VLM real configurado</div>
                  <p className="mt-1 max-w-[70ch] text-sm font-light text-warning/90">
                    Casos incertos estão indo direto para revisão humana. Defina uma chave de API e reinicie o serviço.
                  </p>
                </div>
              </div>
            )}
            {children}
          </div>
        </main>
      </div>
    </div>
  );
}

/** Cabeçalho de tela: título 30px, apoio em 15px light, ações à direita. Sem eyebrow em mono. */
export function PageHeader({
  title, desc, actions,
}: { title: string; desc?: string; actions?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-5">
      <div>
        <h1>{title}</h1>
        {desc && <p className="mt-2 max-w-[70ch] text-[15px] font-light text-muted-foreground">{desc}</p>}
      </div>
      {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
    </div>
  );
}

/** Cabeçalho de seção dentro da tela: título 18px + linha de apoio. */
export function SectionHeader({
  title, desc, actions, className,
}: { title: string; desc?: string; actions?: React.ReactNode; className?: string }) {
  return (
    <div className={cn("flex flex-wrap items-center justify-between gap-4", className)}>
      <div>
        <h2>{title}</h2>
        {desc && <p className="mt-1 text-sm font-light text-muted-foreground">{desc}</p>}
      </div>
      {actions}
    </div>
  );
}
