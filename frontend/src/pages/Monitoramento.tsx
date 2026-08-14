import { useEffect, useState } from "react";
import { Activity, Database, Cpu, Send, RefreshCw } from "lucide-react";
import { api, dt } from "@/lib/api";
import { PageHeader, SectionHeader } from "@/components/AppShell";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

export function Monitoramento() {
  const [d, setD] = useState<any>(null);
  const load = () => api.monitoramento().then(setD).catch(() => {});
  useEffect(() => { load(); const t = setInterval(load, 10000); return () => clearInterval(t); }, []);
  if (!d) return null;
  const s = d.servico;

  const Estado = ({ ok }: { ok: boolean }) =>
    <Badge variant={ok ? "success" : "destructive"}>{ok ? "ok" : "falha"}</Badge>;

  return (
    <div>
      <PageHeader title="Monitoramento"
        desc="Saúde do serviço, operação e acessos — atualiza a cada 10 s."
        actions={
          <span className={"inline-flex items-center gap-2 rounded-lg border px-3 py-2 text-sm " +
            (s.ok ? "border-success/25 bg-success/10 text-success" : "border-destructive/25 bg-destructive/10 text-destructive")}>
            <Activity className="h-4 w-4" /> {s.ok ? "Operacional" : "Degradado"}
          </span>
        } />

      {/* saúde do serviço */}
      <div className="mb-7 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Saude icon={<Database />} rotulo="Banco de dados"><Estado ok={s.banco} /></Saude>
        <Saude icon={<Cpu />} rotulo="Worker análise">
          <Estado ok={s.workers?.pipeline?.ok} />
          <span className="ml-2 font-mono text-[11px] text-muted-foreground">{fmtIdade(s.workers?.pipeline?.idade_seg)}</span>
        </Saude>
        <Saude icon={<Send />} rotulo="Worker entregas">
          <Estado ok={s.workers?.automacoes?.ok} />
          <span className="ml-2 font-mono text-[11px] text-muted-foreground">{fmtIdade(s.workers?.automacoes?.idade_seg)}</span>
        </Saude>
        <Saude icon={<RefreshCw />} rotulo="Fila de ingestão">
          <span className="text-lg font-semibold tabular-nums">{s.fila_ingestao}</span>
        </Saude>
      </div>

      {/* operação */}
      <SectionHeader className="mb-3" title="Operação" />
      <div className="mb-7 grid gap-3 sm:grid-cols-3 lg:grid-cols-5">
        <Stat rotulo="Análises no mês" v={s.analises_no_mes} />
        <Stat rotulo="Fila de revisão" v={s.fila_revisao} />
        <Stat rotulo="Entregas pendentes" v={s.entregas_pendentes} />
        <Stat rotulo="Entregas com falha" v={s.entregas_falhas} alerta={s.entregas_falhas > 0} />
        <Stat rotulo="Casos travados" v={s.casos_travados_analisando} alerta={s.casos_travados_analisando > 0} />
      </div>

      {(s.occurrences_sem_caso > 0) && (
        <div className="mb-7 rounded-lg border border-warning/30 bg-warning/[0.07] px-4 py-3 text-sm text-warning">
          {s.occurrences_sem_caso} ocorrência(s) da YUV ainda sem caso correlacionado (o retorno YUV usa o occurrenceId).
        </div>
      )}

      {/* casos por status */}
      <SectionHeader className="mb-3" title="Casos por status" />
      <Card className="mb-7 p-4">
        <div className="flex flex-wrap gap-2.5">
          {Object.entries(s.casos_por_status || {}).map(([k, v]: any) => (
            <span key={k} className="inline-flex items-center gap-2 rounded-md border border-border bg-secondary px-3 py-1.5 text-[13px]">
              <span className="text-muted-foreground">{k}</span>
              <span className="font-mono font-semibold tabular-nums">{v}</span>
            </span>
          ))}
          {Object.keys(s.casos_por_status || {}).length === 0 && (
            <span className="text-sm font-light text-muted-foreground">Nenhum caso ainda.</span>
          )}
        </div>
      </Card>

      {/* log de acesso */}
      <SectionHeader className="mb-3" title="Log de acesso" desc="Logins, cadastros e tentativas — os 30 mais recentes." />
      <Card className="overflow-hidden">
        <Table className="min-w-[560px]">
          <TableHeader>
            <TableRow><TableHead>Evento</TableHead><TableHead>E-mail</TableHead><TableHead>IP</TableHead><TableHead>Quando</TableHead></TableRow>
          </TableHeader>
          <TableBody>
            {(d.acessos || []).length === 0 ? (
              <TableRow><TableCell colSpan={4} className="py-8 text-center text-sm font-light text-muted-foreground">Sem registros.</TableCell></TableRow>
            ) : d.acessos.map((a: any, i: number) => (
              <TableRow key={i}>
                <TableCell><Badge variant={a.action === "login_falha" ? "destructive" : a.action === "cadastro" ? "default" : "success"}>{a.action}</Badge></TableCell>
                <TableCell className="text-[13px]">{a.email || "—"}</TableCell>
                <TableCell className="font-mono text-[12px] text-muted-foreground">{a.ip || "—"}</TableCell>
                <TableCell className="text-[13px] text-muted-foreground">{dt(a.em)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>
    </div>
  );
}

function Saude({ icon, rotulo, children }: { icon: React.ReactNode; rotulo: string; children: React.ReactNode }) {
  return (
    <Card className="p-4">
      <div className="flex items-center gap-2 text-[12px] uppercase tracking-wide text-muted-foreground/70 [&_svg]:h-4 [&_svg]:w-4">{icon}{rotulo}</div>
      <div className="mt-2 flex items-center">{children}</div>
    </Card>
  );
}

function Stat({ rotulo, v, alerta }: { rotulo: string; v: number; alerta?: boolean }) {
  return (
    <Card className="p-4">
      <div className="text-[12px] uppercase tracking-wide text-muted-foreground/70">{rotulo}</div>
      <div className={"mt-1 text-[24px] font-semibold tabular-nums " + (alerta ? "text-destructive" : "")}>{v}</div>
    </Card>
  );
}

function fmtIdade(s?: number | null) {
  if (s == null) return "—";
  return s < 60 ? `${Math.round(s)}s atrás` : `${Math.round(s / 60)}min atrás`;
}
