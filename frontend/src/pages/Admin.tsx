import { useEffect, useState } from "react";
import { Plus, Building2, Pause, Play, Pencil, X, Copy, Check } from "lucide-react";
import { adminApi, brl, dt } from "@/lib/api";
import { PageHeader, SectionHeader } from "@/components/AppShell";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

export function Admin() {
  const [d, setD] = useState<any>(null);
  const [novo, setNovo] = useState<any>(null);      // form nova empresa
  const [criada, setCriada] = useState<any>(null);  // credenciais (uma vez)
  const [edit, setEdit] = useState<any>(null);      // setup de uma empresa
  const [msg, setMsg] = useState("");

  const load = () => adminApi.visao().then(setD).catch((e) => setMsg(e.message));
  useEffect(() => { load(); }, []);
  if (!d) return null;

  const Stat = ({ r, v }: { r: string; v: string }) => (
    <Card className="p-4">
      <div className="text-[12px] uppercase tracking-wide text-muted-foreground/70">{r}</div>
      <div className="mt-1 text-[26px] font-semibold tabular-nums">{v}</div>
    </Card>
  );

  const criar = () => {
    adminApi.criarEmpresa({
      nome: novo.nome, email_admin: novo.email, senha: novo.senha || null,
      preco_analise_brl: Number(novo.preco) || 0,
      precos_modelo: {
        ...(novo.dms.trim() !== "" ? { dms: Number(novo.dms) || 0 } : {}),
        ...(novo.epi.trim() !== "" ? { epi: Number(novo.epi) || 0 } : {}),
      },
    }).then((r) => { setCriada(r); setNovo(null); load(); })
      .catch((e) => setMsg(e.message));
  };

  const salvarSetup = () => {
    adminApi.setupEmpresa(edit.id, {
      preco_analise_brl: Number(edit.preco) || 0,
      precos_modelo: {
        ...(edit.dms.trim() !== "" ? { dms: Number(edit.dms) || 0 } : {}),
        ...(edit.epi.trim() !== "" ? { epi: Number(edit.epi) || 0 } : {}),
      },
    }).then(() => { setEdit(null); setMsg("Setup salvo"); load(); })
      .catch((e) => setMsg(e.message));
  };

  const alternar = (e: any) =>
    adminApi.setupEmpresa(e.id, { ativa: !e.ativa }).then(load).catch((er) => setMsg(er.message));

  return (
    <div>
      <PageHeader title="Plataforma"
        desc="Gestão da DataVision: empresas, consumo e faturamento — os preços são definidos aqui."
        actions={<Button onClick={() => setNovo({ nome: "", email: "", senha: "", preco: "0", dms: "", epi: "" })}>
          <Plus /> Nova empresa</Button>} />

      {msg && (
        <div className="mb-5 flex items-center justify-between rounded-lg border border-primary/25 bg-primary/[0.07] px-4 py-3 text-sm text-primary">
          <span>{msg}</span><button onClick={() => setMsg("")}><X className="h-4 w-4 opacity-70" /></button>
        </div>
      )}

      <div className="mb-7 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <Stat r="Empresas" v={`${d.empresas_ativas}/${d.empresas_total}`} />
        <Stat r="Análises no mês" v={String(d.analises_mes)} />
        <Stat r="Faturamento no mês" v={brl(d.valor_mes_brl)} />
        <Stat r="Previsto no mês" v={brl(d.previsto_mes_brl)} />
        <Stat r="Mês" v={d.mes} />
      </div>

      {criada && (
        <Card className="mb-6 border-success/30 p-5">
          <SectionHeader className="mb-2" title="Empresa criada — credenciais (aparecem UMA vez)"
            actions={<Button variant="ghost" size="sm" onClick={() => setCriada(null)}><X /> Fechar</Button>} />
          <Cred rotulo="Login do admin" valor={criada.admin_email} />
          {criada.senha_temporaria && <Cred rotulo="Senha temporária" valor={criada.senha_temporaria} />}
          <Cred rotulo="Data Push (configurar na YUV)" valor={location.origin + criada.webhook_url} />
        </Card>
      )}

      {novo && (
        <Card className="mb-6 p-5">
          <SectionHeader className="mb-4" title="Cadastrar empresa (pela plataforma)"
            actions={<Button variant="ghost" size="sm" onClick={() => setNovo(null)}><X /> Fechar</Button>} />
          <div className="grid gap-4 md:grid-cols-2">
            <Campo label="Nome da empresa"><Input value={novo.nome} onChange={(e) => setNovo({ ...novo, nome: e.target.value })} /></Campo>
            <Campo label="E-mail do admin da empresa"><Input value={novo.email} onChange={(e) => setNovo({ ...novo, email: e.target.value })} /></Campo>
            <Campo label="Senha (vazio = gerar temporária)"><Input type="password" value={novo.senha} onChange={(e) => setNovo({ ...novo, senha: e.target.value })} /></Campo>
            <div className="grid grid-cols-3 gap-3">
              <Campo label="Preço padrão"><Input type="number" step="0.001" value={novo.preco} onChange={(e) => setNovo({ ...novo, preco: e.target.value })} /></Campo>
              <Campo label="DMS (opcional)"><Input type="number" step="0.001" value={novo.dms} onChange={(e) => setNovo({ ...novo, dms: e.target.value })} /></Campo>
              <Campo label="EPI (opcional)"><Input type="number" step="0.001" value={novo.epi} onChange={(e) => setNovo({ ...novo, epi: e.target.value })} /></Campo>
            </div>
          </div>
          <div className="mt-5 flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setNovo(null)}>Cancelar</Button>
            <Button disabled={!novo.nome.trim() || !novo.email.includes("@")} onClick={criar}>Criar empresa</Button>
          </div>
        </Card>
      )}

      {edit && (
        <Card className="mb-6 p-5">
          <SectionHeader className="mb-4" title={`Setup — ${edit.nome}`}
            actions={<Button variant="ghost" size="sm" onClick={() => setEdit(null)}><X /> Fechar</Button>} />
          <div className="grid grid-cols-3 gap-3">
            <Campo label="Preço padrão"><Input type="number" step="0.001" value={edit.preco} onChange={(e) => setEdit({ ...edit, preco: e.target.value })} /></Campo>
            <Campo label="DMS (vazio = padrão)"><Input type="number" step="0.001" value={edit.dms} onChange={(e) => setEdit({ ...edit, dms: e.target.value })} /></Campo>
            <Campo label="EPI (vazio = padrão)"><Input type="number" step="0.001" value={edit.epi} onChange={(e) => setEdit({ ...edit, epi: e.target.value })} /></Campo>
          </div>
          <div className="mt-5 flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setEdit(null)}>Cancelar</Button>
            <Button onClick={salvarSetup}>Salvar setup</Button>
          </div>
        </Card>
      )}

      <SectionHeader className="mb-3" title="Empresas cadastradas" />
      <Card className="overflow-hidden">
        <Table className="min-w-[960px]">
          <TableHeader>
            <TableRow>
              <TableHead>Empresa</TableHead>
              <TableHead>Status</TableHead>
              <TableHead className="text-right">Veículos</TableHead>
              <TableHead className="text-right">Análises</TableHead>
              <TableHead className="text-right">Mês</TableHead>
              <TableHead className="text-right">Previsto</TableHead>
              <TableHead>Última análise</TableHead>
              <TableHead>Ações</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {d.empresas.map((e: any) => (
              <TableRow key={e.id}>
                <TableCell>
                  <div className="flex items-center gap-2">
                    <Building2 className="h-4 w-4 text-muted-foreground" />
                    <div>
                      <div className="text-sm font-medium">{e.nome}</div>
                      <div className="font-mono text-[11px] text-muted-foreground">
                        {e.usuarios} usuário(s) · padrão {brl(e.preco_padrao_brl)}
                        {Object.entries(e.precos_modelo || {}).map(([m, v]: any) => ` · ${m} ${brl(v)}`)}
                        {e.tem_yuv ? " · YUV ✓" : ""}
                      </div>
                    </div>
                  </div>
                </TableCell>
                <TableCell><Badge variant={e.ativa ? "success" : "destructive"}>{e.ativa ? "ativa" : "suspensa"}</Badge></TableCell>
                <TableCell className="text-right tabular-nums">{e.veiculos_ativos}</TableCell>
                <TableCell className="text-right tabular-nums">{e.analises_mes}</TableCell>
                <TableCell className="text-right tabular-nums">{brl(e.valor_mes_brl)}</TableCell>
                <TableCell className="text-right tabular-nums">{brl(e.previsto_mes_brl)}</TableCell>
                <TableCell className="text-[13px] text-muted-foreground">{dt(e.ultima_analise)}</TableCell>
                <TableCell>
                  <div className="flex gap-1.5">
                    <Button variant="ghost" size="sm" onClick={() => setEdit({
                      id: e.id, nome: e.nome, preco: String(e.preco_padrao_brl ?? 0),
                      dms: e.precos_modelo?.dms != null ? String(e.precos_modelo.dms) : "",
                      epi: e.precos_modelo?.epi != null ? String(e.precos_modelo.epi) : "",
                    })}><Pencil /> Setup</Button>
                    <Button variant={e.ativa ? "destructive" : "success"} size="sm" onClick={() => alternar(e)}>
                      {e.ativa ? <Pause /> : <Play />}{e.ativa ? "Suspender" : "Reativar"}
                    </Button>
                  </div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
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

function Cred({ rotulo, valor }: { rotulo: string; valor: string }) {
  const [ok, setOk] = useState(false);
  return (
    <div className="mt-2 flex items-center gap-2">
      <span className="w-56 shrink-0 text-[13px] text-muted-foreground">{rotulo}</span>
      <code className="min-w-0 flex-1 truncate rounded border border-border bg-secondary px-2 py-1 font-mono text-[13px]">{valor}</code>
      <button onClick={() => { navigator.clipboard?.writeText(valor); setOk(true); setTimeout(() => setOk(false), 1200); }}
              className="flex items-center gap-1 rounded-md border border-border bg-card px-2 py-1 text-[12px] text-muted-foreground hover:bg-secondary">
        {ok ? <Check className="h-3.5 w-3.5 text-success" /> : <Copy className="h-3.5 w-3.5" />}
      </button>
    </div>
  );
}
