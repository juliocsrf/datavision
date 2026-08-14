import { useEffect, useState } from "react";
import { XCircle, UserCheck, Coins, Gauge, Hourglass, Cpu, Trash2, PlayCircle, ArrowRight, FileText, Boxes, Sparkles } from "lucide-react";
import { api, dt, brl } from "@/lib/api";
import { PageHeader } from "@/components/AppShell";
import { Card, CardContent, CardHeader, CardTitle, CardDescription, CardFooter } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ItemChip } from "@/components/verdict";

const CORES_VEREDITO: Record<string, string> = { rejeitado: "#12B76A", confirmado: "#F04438", incerto: "#F79009" };

export function Overview() {
  const [q, setQ] = useState<any>(null);
  const [casos, setCasos] = useState<any[]>([]);
  useEffect(() => {
    api.qualidade().then(setQ).catch(() => {});
    api.casos({ visibilidade: "feed", limite: "6" }).then(setCasos).catch(() => {});
  }, []);

  const total = q?.total_analisados || 0;
  const pct = (n: number) => (total ? Math.round((n / total) * 100) : 0);
  // índice de falso alerta do equipamento (câmera alertou X; IA não confirmou)
  const fa: any[] = Object.values(q?.falso_alerta_equipamento || {});
  const faFalsos = fa.reduce((a, b: any) => a + (b.falso_alerta || 0), 0);
  const faDecididos = fa.reduce((a, b: any) => a + (b.confirmado || 0) + (b.falso_alerta || 0), 0);

  const vereditos = q
    ? [
        { k: "rejeitado", label: "Sem infração", n: q.por_veredito.rejeitado, nota: "Suprimidos do feed, auditáveis" },
        { k: "confirmado", label: "Infração", n: q.por_veredito.confirmado, nota: "Com evidência e notificação" },
        { k: "incerto", label: "Incerto", n: q.fila_revisao, nota: "Encaminhados à revisão humana" },
      ]
    : [];

  return (
    <div>
      <PageHeader
        title="Visão geral"
        desc="Estado da operação de análise de EPI."
        actions={<Button variant="secondary"><FileText /> Relatório</Button>}
      />

      {!q ? (
        <div className="grid gap-4 [grid-template-columns:repeat(auto-fit,minmax(212px,1fr))]">
          <Skeleton className="h-28" /><Skeleton className="h-28" /><Skeleton className="h-28" /><Skeleton className="h-28" />
        </div>
      ) : (
        <div className="grid gap-4 [grid-template-columns:repeat(auto-fit,minmax(200px,1fr))]">
          <Kpi icon={PlayCircle} label="Vídeos analisados no dia" value={q.analisados_dia ?? 0} sub="desde a 0h (UTC)" />
          <Kpi icon={Hourglass} label="Vídeos na pré-fila" value={q.pre_fila ?? 0} sub="alerta recebido · aguardando vídeo" />
          <Kpi icon={Cpu} label="Vídeos em análise" value={q.em_analise ?? 0} sub="processando agora" />
          <Kpi icon={Trash2} label="Vídeos descartados no dia" value={q.videos_descartados_dia ?? 0} sub="canal/alarme não mapeado/etc" href="#log-yuv" />
          <Kpi icon={UserCheck} label="Em revisão humana" value={q.fila_revisao} sub="aguardando analista" href="#revisao" />
        </div>
      )}

      {!q ? null : (
        <div className="mt-4 grid gap-4 [grid-template-columns:repeat(auto-fit,minmax(200px,1fr))]">
          <Kpi icon={XCircle} label="Infrações confirmadas" value={q.por_veredito.confirmado} sub={`${pct(q.por_veredito.confirmado)}% dos casos analisados`} />
          <Kpi icon={Coins} label="Custo médio por caso" value={brl(q.custo_medio_brl)} sub={`${total} casos analisados`} />
          <Kpi icon={Gauge} label="Latência p95" value={q.latencia_p95_seg != null ? `${q.latencia_p95_seg} s` : "—"} sub="do alerta ao resultado" />
          <Kpi icon={XCircle} label="Falso alerta da câmera"
            value={faDecididos ? `${Math.round((faFalsos / faDecididos) * 100)}%` : "—"}
            sub={`${faFalsos} corrigido(s) pela IA em ${faDecididos} checado(s)`} />
        </div>
      )}

      <div className="mt-8 grid items-start gap-6 lg:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
        <Card className="overflow-hidden">
          <CardHeader className="flex-row items-center justify-between gap-4 space-y-0">
            <div>
              <CardTitle>Últimas infrações confirmadas</CardTitle>
              <CardDescription className="mt-1">Casos com evidência, prontos para tratativa</CardDescription>
            </div>
            <a href="#resultados" className="inline-flex items-center gap-1.5 text-sm font-medium text-primary hover:underline">
              Ver todas <ArrowRight className="h-3.5 w-3.5" />
            </a>
          </CardHeader>

          {casos.length === 0 ? (
            <div className="p-12 text-center text-sm font-light text-muted-foreground">Nenhuma infração confirmada ainda.</div>
          ) : (
            <>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Quando</TableHead>
                    <TableHead>Veículo &amp; motorista</TableHead>
                    <TableHead>Itens de EPI</TableHead>
                    <TableHead className="text-right">Confiança</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {casos.map((c) => (
                    <TableRow key={c.id} data-clickable onClick={() => (location.hash = `caso/${c.id}`)}>
                      <TableCell className="whitespace-nowrap font-mono text-[13px] text-muted-foreground">
                        {dt(c.gate_time || c.criado_em)}
                      </TableCell>
                      <TableCell>
                        <div className="text-sm font-medium text-foreground">{c.placa || c.imei}</div>
                        <div className="mt-0.5 text-[13px] font-light text-muted-foreground">{c.motorista || "—"}</div>
                      </TableCell>
                      <TableCell>
                        <div className="flex flex-wrap gap-1.5">
                          {(c.resultados || []).map((r: any, i: number) => <ItemChip key={i} item={r} />)}
                        </div>
                      </TableCell>
                      <TableCell className="text-right font-mono text-[13px] font-medium text-foreground">
                        {c.confianca ?? "—"}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
              <CardFooter>
                <span className="text-[13px] font-light text-muted-foreground">
                  {casos.length} de {q?.por_veredito?.confirmado ?? "—"} infrações confirmadas
                </span>
                <a href="#resultados" className="text-[13px] font-medium text-primary hover:underline">Abrir Resultados</a>
              </CardFooter>
            </>
          )}
        </Card>

        <div className="flex flex-col gap-6">
          {q && (
            <Card>
              <CardHeader>
                <CardTitle>Vereditos</CardTitle>
                <CardDescription>{total} casos analisados</CardDescription>
              </CardHeader>
              <CardContent className="flex flex-col gap-4">
                {vereditos.map((v) => (
                  <div key={v.k}>
                    <div className="mb-2 flex items-baseline justify-between gap-3">
                      <span className="text-sm font-medium">{v.label}</span>
                      <span className="font-mono text-[13px] text-muted-foreground">{v.n} · {pct(v.n)}%</span>
                    </div>
                    <div className="h-2 overflow-hidden rounded-full bg-secondary">
                      <div className="h-full rounded-full" style={{ width: `${pct(v.n)}%`, background: CORES_VEREDITO[v.k] }} />
                    </div>
                    <p className="mt-2 text-[13px] font-light text-muted-foreground">{v.nota}</p>
                  </div>
                ))}
              </CardContent>
            </Card>
          )}

          <Card>
            <CardHeader>
              <CardTitle>Cadeia em uso</CardTitle>
              <CardDescription>Duas etapas por detecção</CardDescription>
            </CardHeader>
            <CardContent className="flex flex-col gap-3">
              <Etapa icon={Boxes} nome="yolo-epi" versao="v2.3.1" desc="Pré-filtro em nuvem" />
              <div className="ml-[17px] h-4 border-l border-border" />
              <Etapa icon={Sparkles} nome="prompt-epi" versao="v1.4" desc="VLM · reanálise dos escalados" destaque />
              <a href="#modelos" className="mt-1 text-[13px] font-medium text-primary hover:underline">Gerenciar modelos</a>
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}

function Kpi({ icon: Icon, label, value, sub, href }: any) {
  const body = (
    <Card className={"p-5 " + (href ? "transition-colors hover:border-primary/40" : "")}>
      <div className="flex items-center gap-2 text-[13px] font-medium text-muted-foreground">
        <Icon className="h-4 w-4" /> {label}
      </div>
      <div className="mt-3 text-[32px] font-semibold leading-none tracking-tight text-foreground">{value}</div>
      {sub && <div className="mt-2.5 text-[13px] font-light text-muted-foreground">{sub}</div>}
    </Card>
  );
  return href ? <a href={href} className="block">{body}</a> : body;
}

function Etapa({ icon: Icon, nome, versao, desc, destaque }: any) {
  return (
    <div className="flex items-start gap-3">
      <div className={"flex h-[34px] w-[34px] shrink-0 items-center justify-center rounded-lg " + (destaque ? "bg-primary/10" : "bg-secondary")}>
        <Icon className={"h-[18px] w-[18px] " + (destaque ? "text-primary" : "text-muted-foreground")} />
      </div>
      <div className="min-w-0">
        <div className="text-sm font-medium">
          {nome} <span className="font-mono text-xs font-normal text-muted-foreground">{versao}</span>
        </div>
        <div className="mt-0.5 text-[13px] font-light text-muted-foreground">{desc}</div>
      </div>
    </div>
  );
}
