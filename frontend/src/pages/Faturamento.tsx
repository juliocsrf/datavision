import { useEffect, useState } from "react";
import { api, brl, dt } from "@/lib/api";
import { PageHeader, SectionHeader } from "@/components/AppShell";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

const ROTULO_MODELO: Record<string, string> = {
  dms: "DMS · comportamento do motorista",
  epi: "EPI · equipamentos de proteção",
  geral: "Geral",
};

export function Faturamento() {
  const [d, setD] = useState<any>(null);
  const [mes, setMes] = useState<string>("");

  const load = (m?: string) => api.faturamento(m).then((x) => { setD(x); setMes(x.mes); });
  useEffect(() => { load(); }, []);
  if (!d) return null;

  const Stat = ({ rotulo, valor }: { rotulo: string; valor: string }) => (
    <Card className="p-4">
      <div className="text-[12px] uppercase tracking-wide text-muted-foreground/70">{rotulo}</div>
      <div className="mt-1 text-[26px] font-semibold tabular-nums">{valor}</div>
    </Card>
  );

  return (
    <div>
      <PageHeader title="Faturamento"
        desc="Cobrança por veículo × modelo: análises no mês e valor pelo preço de cada modelo."
        actions={
          <select value={mes} onChange={(e) => load(e.target.value)}
                  className="h-10 rounded-md border border-input bg-background px-3 text-sm outline-none focus:border-primary">
            {(d.meses_disponiveis?.length ? d.meses_disponiveis : [mes]).map((m: string) => (
              <option key={m} value={m}>{m}</option>
            ))}
          </select>
        } />

      <div className="mb-7 grid gap-3 sm:grid-cols-3">
        <Stat rotulo="Análises no mês" valor={String(d.total_analises)} />
        <Stat rotulo="Veículos ativos" valor={String(d.imeis_ativos)} />
        <Stat rotulo="Valor total" valor={brl(d.valor_total_brl)} />
      </div>

      <SectionHeader className="mb-3" title="Por modelo" desc="Cada modelo contratado tem seu preço por análise." />
      <div className="mb-7 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {(d.por_modelo || []).length === 0 ? (
          <Card className="p-4 text-sm font-light text-muted-foreground">Nenhuma análise neste mês.</Card>
        ) : d.por_modelo.map((m: any) => (
          <Card key={m.modelo} className="p-4">
            <div className="flex items-center justify-between">
              <Badge>{m.modelo}</Badge>
              <span className="font-mono text-[12px] text-muted-foreground">{brl(m.preco_brl)}/análise</span>
            </div>
            <div className="mt-2 text-[13px] text-muted-foreground">{ROTULO_MODELO[m.modelo] || "Modelo personalizado"}</div>
            <div className="mt-2 flex items-end justify-between">
              <div>
                <div className="text-[22px] font-semibold tabular-nums">{m.analises}</div>
                <div className="text-[12px] text-muted-foreground">análises · {m.veiculos} veículo(s)</div>
              </div>
              <div className="text-[18px] font-semibold tabular-nums">{brl(m.valor_brl)}</div>
            </div>
          </Card>
        ))}
      </div>

      <SectionHeader className="mb-3" title="Por veículo (IMEI)" />
      <Card className="overflow-hidden">
        <Table className="min-w-[720px]">
          <TableHeader>
            <TableRow>
              <TableHead>IMEI</TableHead>
              <TableHead>Modelos</TableHead>
              <TableHead className="text-right">Análises</TableHead>
              <TableHead className="text-right">Valor</TableHead>
              <TableHead>Última análise</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {d.por_imei.length === 0 ? (
              <TableRow><TableCell colSpan={5} className="py-10 text-center text-sm font-light text-muted-foreground">
                Nenhuma análise neste mês.
              </TableCell></TableRow>
            ) : d.por_imei.map((r: any) => (
              <TableRow key={r.imei}>
                <TableCell className="font-mono text-[13px]">{r.imei}</TableCell>
                <TableCell>
                  <div className="flex flex-wrap gap-1.5">
                    {[...new Set(r.modelos)].map((m: any) => <Badge key={m} variant="muted">{m}</Badge>)}
                  </div>
                </TableCell>
                <TableCell className="text-right tabular-nums">{r.analises}</TableCell>
                <TableCell className="text-right tabular-nums">{brl(r.valor_brl)}</TableCell>
                <TableCell className="text-[13px] text-muted-foreground">{dt(r.ultima_em)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>
    </div>
  );
}
