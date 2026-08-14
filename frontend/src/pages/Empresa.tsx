import { useEffect, useState } from "react";
import { Save, Link2, Copy, Check } from "lucide-react";
import { api } from "@/lib/api";
import { PageHeader, SectionHeader } from "@/components/AppShell";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export function Empresa() {
  const [e, setE] = useState<any>(null);
  const [nome, setNome] = useState("");
  const [base, setBase] = useState("");
  const [tokenYuv, setTokenYuv] = useState("");
  const [msg, setMsg] = useState("");
  const [copiado, setCopiado] = useState(false);

  const load = () => api.empresa().then((d) => {
    setE(d); setNome(d.nome); setBase(d.yuv_api_base || ""); setTokenYuv("");
  });
  useEffect(() => { load(); }, []);
  if (!e) return null;

  const salvar = () => {
    const body: any = { nome, yuv_api_base: base };
    if (tokenYuv !== "") body.yuv_api_token = tokenYuv;   // vazio mantém o atual
    api.salvarEmpresa(body)
      .then(() => { setMsg("Empresa atualizada"); setTimeout(load, 400); })
      .catch((err) => setMsg(err.message));
  };

  const urlCompleta = location.origin + e.webhook_url;
  const copiar = () => { navigator.clipboard?.writeText(urlCompleta); setCopiado(true); setTimeout(() => setCopiado(false), 1500); };

  return (
    <div>
      <PageHeader title="Empresa"
        desc="Conexão com a YUV e parâmetros de faturamento da sua empresa."
        actions={<Button onClick={salvar}><Save /> Salvar</Button>} />

      {msg && <div className="mb-5 rounded-lg border border-primary/25 bg-primary/[0.07] px-4 py-3 text-sm text-primary">{msg}</div>}

      <Card className="mb-6 p-5">
        <SectionHeader className="mb-4" title="Dados da empresa" />
        <div className="grid gap-4 md:grid-cols-2">
          <Campo label="Nome"><Input value={nome} onChange={(ev) => setNome(ev.target.value)} /></Campo>
          <Campo label="Plano contratado (definido pela DataVision)">
            <div className="flex min-h-[40px] flex-wrap items-center gap-2 rounded-md border border-border bg-secondary/60 px-3 py-2 text-[13px]">
              <span>padrão <b className="font-mono">{(e.preco_analise_brl ?? 0).toLocaleString("pt-BR", { style: "currency", currency: "BRL", minimumFractionDigits: 2 })}</b>/análise</span>
              {Object.entries(e.precos_modelo || {}).map(([m, v]: any) => (
                <span key={m} className="rounded border border-border bg-card px-1.5 py-0.5 font-mono text-[12px]">
                  {m}: {Number(v).toLocaleString("pt-BR", { style: "currency", currency: "BRL", minimumFractionDigits: 2 })}
                </span>
              ))}
            </div>
          </Campo>
        </div>
        <p className="mt-3 text-[13px] font-light text-muted-foreground">
          A cobrança é por <span className="font-medium text-foreground">veículo × modelo</span> (DMS, EPI ou
          modelo personalizado). Os preços são definidos pela plataforma — para alterar o plano, fale com a DataVision.
        </p>
      </Card>

      <Card className="mb-6 p-5">
        <SectionHeader className="mb-4" title="Conexão com a YUV"
          desc="Cada empresa é um cliente da YUV, com sua própria API e token." />
        <div className="grid gap-4">
          <Campo label="URL base da API YUV">
            <Input value={base} onChange={(ev) => setBase(ev.target.value)} placeholder="https://api.cloud-services.yuv.com.br" />
          </Campo>
          <Campo label={"Token da API YUV" + (e.tem_yuv_token ? ` (atual: ${e.yuv_api_token_mascarado})` : "")}>
            <Input type="password" value={tokenYuv} onChange={(ev) => setTokenYuv(ev.target.value)}
                   placeholder={e.tem_yuv_token ? "deixe em branco para manter" : "cole o Bearer token da YUV"} />
          </Campo>
        </div>
      </Card>

      <Card className="p-5">
        <SectionHeader className="mb-4" title="Data Push (recepção)"
          desc="Configure na YUV este endpoint para enviar alarmes, mídia e ocorrências a você." />
        <div className="flex items-center gap-2 rounded-lg border border-border bg-[hsl(var(--sidebar))] p-3">
          <Link2 className="h-4 w-4 shrink-0 text-muted-foreground" />
          <code className="min-w-0 flex-1 truncate font-mono text-[13px] text-foreground">{urlCompleta}</code>
          <button onClick={copiar} className="flex items-center gap-1.5 rounded-md border border-border bg-card px-2 py-1 text-[12px] text-muted-foreground hover:bg-secondary">
            {copiado ? <Check className="h-3.5 w-3.5 text-success" /> : <Copy className="h-3.5 w-3.5" />}
            {copiado ? "copiado" : "copiar"}
          </button>
        </div>
        <p className="mt-2 text-[13px] font-light text-muted-foreground">
          A YUV faz <span className="font-mono text-[12px]">POST</span> em <span className="font-mono text-[12px]">{e.webhook_url}/jc450/pushAlarm</span>,
          <span className="font-mono text-[12px]"> …/pushAlarmFile</span> e <span className="font-mono text-[12px]">…/occurrence</span>.
        </p>
      </Card>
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
