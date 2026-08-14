import { useEffect, useState } from "react";
import { api, brl, ROTULOS } from "@/lib/api";
import { PageHeader } from "@/components/AppShell";
import { Card, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

export function Qualidade() {
  const [q, setQ] = useState<any>(null);
  useEffect(() => { api.qualidade().then(setQ).catch(() => {}); }, []);
  if (!q) return null;

  const kpis = [
    { k: "Infrações confirmadas", v: q.por_veredito.confirmado, sub: "entraram no feed com evidência" },
    { k: "Casos sem infração", v: q.por_veredito.rejeitado, sub: "suprimidos, visíveis em Auditoria" },
    { k: "Fila de revisão", v: q.fila_revisao, sub: "aguardando analista" },
    { k: "Custo médio por caso", v: brl(q.custo_medio_brl), sub: `sobre ${q.total_analisados} casos` },
    { k: "Latência p95", v: q.latencia_p95_seg != null ? `${q.latencia_p95_seg} s` : "—", sub: "do alerta ao resultado" },
    {
      k: "Precisão amostrada",
      v: q.precisao_amostrada != null ? `${(q.precisao_amostrada * 100).toFixed(1)}%` : "—",
      sub: "só sobre os casos revisados por humano",
    },
  ];

  const porDeteccao = Object.entries(q.por_deteccao || {}) as any[];

  return (
    <div>
      <PageHeader
        title="Qualidade & custo"
        desc={`Sobre ${q.total_analisados} caso(s) analisado(s). Precisão é medida em amostra revisada por humano — não é acurácia do modelo inteiro.`}
      />

      <div className="mb-6 grid gap-4 [grid-template-columns:repeat(auto-fit,minmax(248px,1fr))]">
        {kpis.map((x) => (
          <Card key={x.k} className="p-5">
            <div className="text-[13px] font-medium text-muted-foreground">{x.k}</div>
            <div className="mt-2.5 text-[30px] font-semibold leading-none tracking-tight text-foreground">{x.v}</div>
            <div className="mt-2.5 text-[13px] font-light text-muted-foreground">{x.sub}</div>
          </Card>
        ))}
      </div>

      <Card className="overflow-hidden">
        <CardHeader>
          <CardTitle>Por detecção</CardTitle>
          <CardDescription>Quantos itens cada detecção produziu em cada veredito</CardDescription>
        </CardHeader>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Detecção</TableHead>
              <TableHead className="text-right">Infrações</TableHead>
              <TableHead className="text-right">Conformes</TableHead>
              <TableHead className="text-right">Incertos</TableHead>
              <TableHead className="text-right">Participação</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {porDeteccao.length === 0 ? (
              <TableRow>
                <TableCell colSpan={5} className="py-10 text-center text-muted-foreground">Sem dados ainda.</TableCell>
              </TableRow>
            ) : (
              porDeteccao.map(([d, v]: any) => {
                const total = (v.infracao || 0) + (v.conforme || 0) + (v.incerto || 0);
                const pct = total ? Math.round(((v.conforme || 0) / total) * 100) : 0;
                return (
                  <TableRow key={d}>
                    <TableCell className="text-sm font-medium text-foreground">{ROTULOS[d] || d}</TableCell>
                    <TableCell className="text-right font-mono text-[13px] text-destructive">{v.infracao}</TableCell>
                    <TableCell className="text-right font-mono text-[13px] text-success">{v.conforme}</TableCell>
                    <TableCell className="text-right font-mono text-[13px] text-warning">{v.incerto}</TableCell>
                    <TableCell>
                      <div className="flex items-center justify-end gap-2.5">
                        <div className="h-[7px] w-[92px] overflow-hidden rounded-full bg-secondary">
                          <div className="h-full rounded-full bg-primary" style={{ width: `${pct}%` }} />
                        </div>
                        <span className="min-w-[52px] text-right font-mono text-[13px] font-medium text-foreground">
                          {pct}% ok
                        </span>
                      </div>
                    </TableCell>
                  </TableRow>
                );
              })
            )}
          </TableBody>
        </Table>
      </Card>
    </div>
  );
}
