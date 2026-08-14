import { useEffect, useState } from "react";
import {
  Webhook, Plus, Send, Trash2, Pencil, Mail, ScrollText, Copy, Check,
  X, PlugZap, CornerUpLeft,
} from "lucide-react";
import { api, dt } from "@/lib/api";
import { PageHeader, SectionHeader } from "@/components/AppShell";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Badge } from "@/components/ui/badge";

type Cat = {
  conectores: Record<string, string>;
  eventos: Record<string, string>;
  vereditos: Record<string, string>;
  deteccoes: Record<string, string>;
  presets: Record<string, { connector: string; dica: string }>;
  grupos: string[];
  yuv_vereditos: string[];
};

const vazio = () => ({
  id: 0, nome: "", conector: "webhook", ativa: true, url: "", secret: "",
  headers_txt: "", email_to: "", eventos: [] as string[], vereditos: [] as string[],
  deteccoes: [] as string[], grupos: [] as string[], min_confianca: 0,
  yuv_status: {} as Record<string, string>, yuv_obs: "", yuv_driver: "",
});

// chips de seleção múltipla — vazio significa "todos"
function Chips({ opcoes, sel, onToggle }: {
  opcoes: [string, string][]; sel: string[]; onToggle: (k: string) => void;
}) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {opcoes.map(([k, label]) => {
        const on = sel.includes(k);
        return (
          <button
            key={k}
            type="button"
            onClick={() => onToggle(k)}
            className={
              "rounded-md border px-2.5 py-1 text-[13px] transition-colors " +
              (on
                ? "border-primary/40 bg-primary/10 font-medium text-primary"
                : "border-border bg-card text-muted-foreground hover:bg-secondary")
            }
          >
            {label}
          </button>
        );
      })}
    </div>
  );
}

function parseHeaders(txt: string): Record<string, string> {
  const h: Record<string, string> = {};
  txt.split("\n").forEach((l) => {
    const i = l.indexOf(":");
    if (i > 0) {
      const k = l.slice(0, i).trim();
      const v = l.slice(i + 1).trim();
      if (k) h[k] = v;
    }
  });
  return h;
}

const STATUS_VARIANT: Record<string, any> = {
  entregue: "success", registrada: "default", falhou: "destructive",
  pendente: "warning", descartada: "muted",
};

export function Automacoes() {
  const [data, setData] = useState<any>(null);
  const [cat, setCat] = useState<Cat | null>(null);
  const [form, setForm] = useState<any>(null);          // null = editor fechado
  const [msg, setMsg] = useState("");
  const [entregas, setEntregas] = useState<Record<number, any[]>>({});
  const [verEvento, setVerEvento] = useState(false);
  const [copiado, setCopiado] = useState(false);

  const load = () =>
    api.automacoes().then((d) => { setData(d); setCat(d.catalogo); });
  useEffect(() => { load(); }, []);
  if (!data || !cat) return null;

  const set = (patch: any) => setForm((f: any) => ({ ...f, ...patch }));
  const toggle = (campo: string, k: string) =>
    setForm((f: any) => ({
      ...f,
      [campo]: f[campo].includes(k) ? f[campo].filter((x: string) => x !== k) : [...f[campo], k],
    }));

  const editar = (a: any) =>
    setForm({
      id: a.id, nome: a.nome, conector: a.conector, ativa: a.ativa, url: a.url || "",
      secret: "", email_to: a.email_to || "",
      headers_txt: Object.entries(a.headers || {}).map(([k, v]) => `${k}: ${v}`).join("\n"),
      eventos: a.eventos || [], vereditos: a.vereditos || [], deteccoes: a.deteccoes || [],
      grupos: a.grupos || [], min_confianca: a.min_confianca || 0,
      yuv_status: (a.opcoes || {}).status_map || {},
      yuv_obs: (a.opcoes || {}).observacoes || "",
      yuv_driver: (a.opcoes || {}).driver_id_default ?? "",
    });

  const salvar = () => {
    const opcoes: any = {};
    if (form.conector === "yuv") {
      opcoes.status_map = Object.fromEntries(
        Object.entries(form.yuv_status || {}).filter(([, v]) => (v as string)?.trim())
      );
      if (form.yuv_obs) opcoes.observacoes = form.yuv_obs;
      if (String(form.yuv_driver).trim()) opcoes.driver_id_default = Number(form.yuv_driver);
    }
    const body: any = {
      name: form.nome, connector: form.conector, active: form.ativa,
      url: form.url || null, email_to: form.email_to || null,
      headers: parseHeaders(form.headers_txt || ""),
      eventos: form.eventos, vereditos: form.vereditos, deteccoes: form.deteccoes,
      grupos: form.grupos, min_confianca: Number(form.min_confianca) || 0, opcoes,
    };
    if (form.secret !== "") body.secret = form.secret;      // "" mantém o atual ao editar
    const p = form.id
      ? api.atualizarAutomacao(form.id, body)
      : api.criarAutomacao({ ...body, secret: form.secret || null });
    p.then(() => { setMsg(form.id ? "Automação atualizada" : "Automação criada"); setForm(null); load(); })
      .catch((e) => setMsg(e.message));
  };

  const excluir = (a: any) => {
    if (!confirm(`Excluir a automação "${a.nome}"?`)) return;
    api.excluirAutomacao(a.id).then(() => { setMsg("Automação excluída"); load(); });
  };

  const testar = (a: any) => {
    setMsg(`Enviando evento de teste para "${a.nome}"…`);
    api.testarAutomacao(a.id)
      .then((r) => setMsg(r.ok
        ? `Teste entregue a "${a.nome}" (HTTP ${r.response_code ?? "—"})`
        : `Teste falhou em "${a.nome}": ${r.erro || r.status}`))
      .catch((e) => setMsg(e.message));
  };

  const verEntregas = (a: any) =>
    api.entregasAutomacao(a.id).then((e) => setEntregas((m) => ({ ...m, [a.id]: e })));

  const copiarExemplo = () => {
    navigator.clipboard?.writeText(JSON.stringify(data.exemplo_evento, null, 2));
    setCopiado(true); setTimeout(() => setCopiado(false), 1500);
  };

  const aplicarPreset = (k: string) => {
    const p = cat.presets[k];
    if (p) set({ conector: p.connector });
  };

  const resumoGatilho = (a: any) => {
    const partes = [
      a.eventos?.length ? a.eventos.map((e: string) => cat.eventos[e]).join(", ") : "todos os eventos",
      a.vereditos?.length ? a.vereditos.map((v: string) => cat.vereditos[v]).join(", ") : "todos os vereditos",
    ];
    if (a.deteccoes?.length) partes.push(a.deteccoes.map((d: string) => cat.deteccoes[d]).join(", "));
    if (a.grupos?.length) partes.push(`grupos: ${a.grupos.join(", ")}`);
    if (a.min_confianca) partes.push(`confiança ≥ ${a.min_confianca}`);
    return partes.join(" · ");
  };

  return (
    <div>
      <PageHeader
        title="Automações"
        desc="Conecte cada detecção ao seu fluxo (n8n, Make, Zapier ou HTTP) e crie ações a partir do que a IA encontra. O evento sai assinado; o seu fluxo faz o resto — com qualquer conector."
        actions={<Button onClick={() => setForm(vazio())}><Plus /> Nova automação</Button>}
      />

      {msg && (
        <div className="mb-5 flex items-center justify-between gap-3 rounded-lg border border-primary/25 bg-primary/[0.07] px-4 py-3 text-sm text-primary">
          <span>{msg}</span>
          <button onClick={() => setMsg("")}><X className="h-4 w-4 opacity-70" /></button>
        </div>
      )}

      {/* como funciona + exemplo de payload */}
      <Card className="mb-7 p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex items-start gap-3">
            <div className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary">
              <PlugZap className="h-5 w-5" />
            </div>
            <div>
              <div className="text-sm font-semibold">Como funciona</div>
              <p className="mt-1 max-w-[80ch] text-sm font-light text-muted-foreground">
                Quando um caso é tratado, o DataVision faz um <span className="font-mono text-[12px]">POST</span> JSON
                para o endpoint do seu fluxo (o nó <span className="font-medium">Webhook</span> do n8n, por exemplo).
                Se você definir um segredo, o corpo vem assinado em <span className="font-mono text-[12px]">X-DataVision-Signature</span> (HMAC-SHA256).
                A partir daí, use qualquer conector do n8n/Make/Zapier — Slack, WhatsApp, planilha, ERP — sem depender do DataVision.
              </p>
            </div>
          </div>
          <Button variant="secondary" size="sm" onClick={() => setVerEvento((v) => !v)}>
            <ScrollText /> {verEvento ? "Ocultar exemplo" : "Ver exemplo do evento"}
          </Button>
        </div>
        {verEvento && (
          <div className="relative mt-4">
            <button
              onClick={copiarExemplo}
              className="absolute right-2 top-2 flex items-center gap-1.5 rounded-md border border-border bg-card px-2 py-1 text-[12px] text-muted-foreground hover:bg-secondary"
            >
              {copiado ? <Check className="h-3.5 w-3.5 text-success" /> : <Copy className="h-3.5 w-3.5" />}
              {copiado ? "copiado" : "copiar"}
            </button>
            <pre className="max-h-[360px] overflow-auto rounded-lg border border-border bg-[hsl(var(--sidebar))] p-4 font-mono text-[12px] leading-relaxed text-muted-foreground">
{JSON.stringify(data.exemplo_evento, null, 2)}
            </pre>
          </div>
        )}
      </Card>

      {/* editor */}
      {form && (
        <Card className="mb-7 p-5">
          <SectionHeader
            className="mb-4"
            title={form.id ? "Editar automação" : "Nova automação"}
            desc="Vazio em qualquer filtro significa “todos”."
            actions={<Button variant="ghost" size="sm" onClick={() => setForm(null)}><X /> Fechar</Button>}
          />

          <div className="grid gap-5 md:grid-cols-2">
            <Campo label="Nome">
              <Input value={form.nome} onChange={(e) => set({ nome: e.target.value })}
                     placeholder="Ex.: Alerta de capacete no n8n" />
            </Campo>

            <Campo label="Conector">
              <div className="flex flex-wrap items-center gap-1.5">
                {Object.entries(cat.conectores).map(([k, label]) => (
                  <button
                    key={k}
                    type="button"
                    onClick={() => set({ conector: k })}
                    className={
                      "flex items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-[13px] transition-colors " +
                      (form.conector === k
                        ? "border-primary/40 bg-primary/10 font-medium text-primary"
                        : "border-border bg-card text-muted-foreground hover:bg-secondary")
                    }
                  >
                    {k === "email" ? <Mail className="h-3.5 w-3.5" />
                      : k === "yuv" ? <CornerUpLeft className="h-3.5 w-3.5" />
                      : <Webhook className="h-3.5 w-3.5" />}
                    {label}
                  </button>
                ))}
              </div>
            </Campo>
          </div>

          {form.conector === "webhook" ? (
            <div className="mt-5 grid gap-5">
              <div className="flex flex-wrap gap-1.5">
                <span className="mr-1 self-center text-[12px] text-muted-foreground">Preencher para:</span>
                {["n8n", "make", "zapier", "http"].map((k) => (
                  <button key={k} type="button" onClick={() => aplicarPreset(k)}
                          className="rounded-md border border-border bg-card px-2 py-1 text-[12px] text-muted-foreground hover:bg-secondary">
                    {k === "http" ? "HTTP genérico" : k}
                  </button>
                ))}
              </div>
              <Campo label="URL de destino">
                <Input value={form.url} onChange={(e) => set({ url: e.target.value })}
                       placeholder="https://seu-n8n/webhook/abc123" />
              </Campo>
              <div className="grid gap-5 md:grid-cols-2">
                <Campo label="Segredo (assinatura HMAC — opcional)">
                  <Input type="password" value={form.secret} onChange={(e) => set({ secret: e.target.value })}
                         placeholder={form.id ? "deixe em branco para manter" : "opcional"} />
                </Campo>
                <Campo label="Cabeçalhos extras (um por linha: Chave: valor)">
                  <textarea
                    className="min-h-[40px] w-full rounded-md border border-input bg-background px-3 py-2 font-mono text-[13px] outline-none focus:border-primary"
                    rows={2}
                    value={form.headers_txt}
                    onChange={(e) => set({ headers_txt: e.target.value })}
                    placeholder="Authorization: Bearer xxxxx"
                  />
                </Campo>
              </div>
            </div>
          ) : form.conector === "yuv" ? (
            <div className="mt-5 grid gap-5">
              <div className="rounded-lg border border-border bg-[hsl(var(--sidebar))] p-3 text-[13px] font-light text-muted-foreground">
                Devolve o resultado à YUV com um <span className="font-mono text-[12px]">POST</span> no
                endpoint de callback que <strong>a YUV precisa expor</strong> (contrato em
                <span className="font-mono text-[12px]"> docs/yuv/result-callback.md</span>). O corpo traz o
                resultado completo e o <span className="font-mono text-[12px]">occurrenceId</span> (do Data Push
                <span className="font-mono text-[12px]"> /occurrence</span>, correlacionado ao caso por IMEI + horário)
                para a YUV amarrar à ocorrência.
              </div>
              <Campo label="URL de callback (endpoint que a YUV vai expor)">
                <Input value={form.url} onChange={(e) => set({ url: e.target.value })}
                       placeholder="https://api.yuv.com.br/datavision/resultado" />
              </Campo>
              <div className="grid gap-5 md:grid-cols-2">
                <Campo label="Autenticação (cabeçalho — ex.: Authorization: Bearer …)">
                  <textarea
                    className="min-h-[40px] w-full rounded-md border border-input bg-background px-3 py-2 font-mono text-[13px] outline-none focus:border-primary"
                    rows={2}
                    value={form.headers_txt}
                    onChange={(e) => set({ headers_txt: e.target.value })}
                    placeholder="Authorization: Bearer xxxxx"
                  />
                </Campo>
                <Campo label="driverId padrão (opcional, se o caso não trouxer motorista)">
                  <Input type="number" value={form.yuv_driver}
                         onChange={(e) => set({ yuv_driver: e.target.value })} placeholder="ex.: 102" />
                </Campo>
              </div>
              <Campo label="Mapa de status — opcional (monta a 'tratativa_sugerida': veredito → status da YUV)">
                <div className="grid gap-2.5 sm:grid-cols-3">
                  {cat.yuv_vereditos.map((v) => (
                    <div key={v} className="flex flex-col gap-1">
                      <span className="text-[12px] text-muted-foreground">{cat.vereditos[v] || v}</span>
                      <Input
                        value={(form.yuv_status || {})[v] || ""}
                        onChange={(e) => set({ yuv_status: { ...form.yuv_status, [v]: e.target.value } })}
                        placeholder={v === "confirmado" ? "ex.: withRisk" : v === "rejeitado" ? "ex.: noRisk" : "ex.: pending"}
                      />
                    </div>
                  ))}
                </div>
              </Campo>
              <Campo label="Observação da tratativa (variáveis: {infracoes} {veredito} {confianca} {caso_id})">
                <Input value={form.yuv_obs} onChange={(e) => set({ yuv_obs: e.target.value })}
                       placeholder="DataVision: {infracoes} (confiança {confianca})" />
              </Campo>
            </div>
          ) : (
            <div className="mt-5">
              <Campo label="Destinatários (e-mails separados por vírgula)">
                <Input value={form.email_to} onChange={(e) => set({ email_to: e.target.value })}
                       placeholder="seguranca@empresa.com, gestor@empresa.com" />
              </Campo>
            </div>
          )}

          <div className="mt-6 grid gap-5 md:grid-cols-2">
            <Campo label="Eventos"><Chips opcoes={Object.entries(cat.eventos)} sel={form.eventos} onToggle={(k) => toggle("eventos", k)} /></Campo>
            <Campo label="Vereditos"><Chips opcoes={Object.entries(cat.vereditos)} sel={form.vereditos} onToggle={(k) => toggle("vereditos", k)} /></Campo>
            <Campo label="Detecções"><Chips opcoes={Object.entries(cat.deteccoes)} sel={form.deteccoes} onToggle={(k) => toggle("deteccoes", k)} /></Campo>
            {cat.grupos.length > 0 && (
              <Campo label="Grupos"><Chips opcoes={cat.grupos.map((g) => [g, g] as [string, string])} sel={form.grupos} onToggle={(k) => toggle("grupos", k)} /></Campo>
            )}
          </div>

          <div className="mt-6 flex flex-wrap items-end justify-between gap-5">
            <div className="flex items-center gap-6">
              <Campo label="Confiança mínima">
                <Input type="number" step="0.01" min="0" max="1" className="w-28 font-mono text-[13px]"
                       value={form.min_confianca} onChange={(e) => set({ min_confianca: e.target.value })} />
              </Campo>
              <label className="flex items-center gap-2.5 pb-2 text-sm">
                <Switch checked={form.ativa} onCheckedChange={(v) => set({ ativa: v })} /> Ativa
              </label>
            </div>
            <div className="flex gap-2">
              <Button variant="secondary" onClick={() => setForm(null)}>Cancelar</Button>
              <Button onClick={salvar}>{form.id ? "Salvar" : "Criar automação"}</Button>
            </div>
          </div>
        </Card>
      )}

      {/* lista */}
      <SectionHeader className="mb-4" title="Suas automações"
        desc={`${data.automacoes.length} configurada(s)`} />

      {data.automacoes.length === 0 ? (
        <Card className="flex flex-col items-center gap-3 p-10 text-center">
          <Webhook className="h-8 w-8 text-muted-foreground/60" />
          <div className="text-sm font-medium">Nenhuma automação ainda</div>
          <p className="max-w-[52ch] text-sm font-light text-muted-foreground">
            Crie a primeira para começar a enviar as detecções ao seu fluxo (n8n, Make, Zapier) ou por e-mail.
          </p>
          <Button onClick={() => setForm(vazio())}><Plus /> Nova automação</Button>
        </Card>
      ) : (
        <div className="flex flex-col gap-3">
          {data.automacoes.map((a: any) => (
            <Card key={a.id} className="p-4">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[15px] font-semibold">{a.nome}</span>
                    <Badge variant={a.conector === "email" ? "muted" : "default"}>
                      {a.conector === "email" ? <Mail /> : a.conector === "yuv" ? <CornerUpLeft /> : <Webhook />}
                      {a.conector === "email" ? "E-mail" : a.conector === "yuv" ? "YUV" : "Webhook"}
                    </Badge>
                    {a.tem_secret && <Badge variant="outline">assinado</Badge>}
                    <Badge variant={a.ativa ? "success" : "muted"}>{a.ativa ? "ativa" : "inativa"}</Badge>
                  </div>
                  <div className="mt-1.5 truncate font-mono text-[12px] text-muted-foreground">
                    {a.conector === "email" ? a.email_to : a.url}
                  </div>
                  <div className="mt-1 text-[13px] font-light text-muted-foreground">{resumoGatilho(a)}</div>
                </div>
                <div className="flex shrink-0 flex-wrap items-center gap-2">
                  <Button variant="secondary" size="sm" onClick={() => testar(a)}><Send /> Testar</Button>
                  <Button variant="ghost" size="sm" onClick={() => verEntregas(a)}><ScrollText /> Entregas</Button>
                  <Button variant="ghost" size="sm" onClick={() => editar(a)}><Pencil /> Editar</Button>
                  <Button variant="destructive" size="sm" onClick={() => excluir(a)}><Trash2 /></Button>
                </div>
              </div>

              {entregas[a.id] && (
                <div className="mt-4 rounded-lg border border-border bg-[hsl(var(--sidebar))] p-3">
                  <div className="mb-2 text-[12px] font-semibold uppercase tracking-wide text-muted-foreground/70">
                    Últimas entregas
                  </div>
                  {entregas[a.id].length === 0 ? (
                    <div className="text-[13px] font-light text-muted-foreground">Nenhuma entrega ainda.</div>
                  ) : (
                    <div className="flex flex-col gap-1.5">
                      {entregas[a.id].map((d: any) => (
                        <div key={d.id} className="flex flex-wrap items-center gap-3 text-[13px]">
                          <Badge variant={STATUS_VARIANT[d.status] || "muted"}>{d.status}</Badge>
                          <span className="text-muted-foreground">{d.evento}</span>
                          {d.caso_id ? <span className="font-mono text-[12px] text-muted-foreground">caso #{d.caso_id}</span> : null}
                          <span className="font-mono text-[12px] text-muted-foreground">
                            {d.response_code ? `HTTP ${d.response_code}` : ""}{d.tentativas ? ` · ${d.tentativas}x` : ""}
                          </span>
                          {d.erro && <span className="text-destructive">{d.erro}</span>}
                          <span className="ml-auto font-mono text-[12px] text-muted-foreground/70">{dt(d.criada_em)}</span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}

function Campo({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5">
      <label className="text-[13px] font-medium text-muted-foreground">{label}</label>
      {children}
    </div>
  );
}
