import { useEffect, useState } from "react";
import { SlidersHorizontal, Boxes, UserCheck, GraduationCap, PlugZap, FileClock } from "lucide-react";
import { api, dt } from "@/lib/api";
import { PageHeader } from "@/components/AppShell";
import { Card, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ItemChip } from "@/components/verdict";

// Ícone por tipo de ação auditada — cai no genérico quando a ação é nova.
const ICONE = (acao: string) => {
  const a = (acao || "").toLowerCase();
  if (a.includes("politica") || a.includes("regra")) return SlidersHorizontal;
  if (a.includes("modelo") || a.includes("promo")) return Boxes;
  if (a.includes("revis")) return UserCheck;
  if (a.includes("retrein") || a.includes("treino")) return GraduationCap;
  if (a.includes("webhook") || a.includes("tenant") || a.includes("integr")) return PlugZap;
  return FileClock;
};

// O detalhe do evento pode vir como string OU objeto JSON — renderiza legível sem
// quebrar o React (renderizar um objeto como filho lança erro e derruba a página).
function fmtDetalhe(d: any): string {
  if (d == null) return "";
  if (typeof d === "string") return d;
  if (typeof d !== "object") return String(d);
  return Object.entries(d)
    .map(([k, v]) => `${k}: ${v && typeof v === "object" ? JSON.stringify(v) : v}`)
    .join(" · ");
}

export function Auditoria() {
  const [a, setA] = useState<any>(null);
  useEffect(() => { api.auditoria().then(setA).catch(() => {}); }, []);
  if (!a) return null;

  return (
    <div>
      <PageHeader
        title="Auditoria"
        desc="Casos suprimidos e toda mutação de configuração. Nada é apagado — só deixa de aparecer no feed."
      />

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
        <Card className="overflow-hidden">
          <CardHeader>
            <CardTitle>Casos suprimidos</CardTitle>
            <CardDescription>Analisados e rejeitados — sem infração</CardDescription>
          </CardHeader>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Quando</TableHead>
                <TableHead>Veículo</TableHead>
                <TableHead>Itens</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {a.casos_suprimidos.length === 0 ? (
                <TableRow>
                  <TableCell colSpan={3} className="py-10 text-center text-muted-foreground">Nenhum caso suprimido.</TableCell>
                </TableRow>
              ) : (
                a.casos_suprimidos.map((c: any) => (
                  <TableRow key={c.id} data-clickable onClick={() => (location.hash = `caso/${c.id}`)}>
                    <TableCell className="whitespace-nowrap font-mono text-[13px] text-muted-foreground">
                      {dt(c.criado_em)}
                    </TableCell>
                    <TableCell className="text-sm font-medium text-foreground">{c.placa || c.imei}</TableCell>
                    <TableCell>
                      <div className="flex flex-wrap gap-1.5">
                        {(c.resultados || []).map((r: any, i: number) => <ItemChip key={i} item={r} />)}
                      </div>
                    </TableCell>
                  </TableRow>
                ))
              )}
            </TableBody>
          </Table>
        </Card>

        <Card className="overflow-hidden">
          <CardHeader>
            <CardTitle>Eventos</CardTitle>
            <CardDescription>Quem mudou o quê, e quando</CardDescription>
          </CardHeader>
          <div className="flex flex-col">
            {a.eventos.length === 0 ? (
              <div className="p-10 text-center text-sm font-light text-muted-foreground">Nenhum evento registrado.</div>
            ) : (
              a.eventos.map((e: any, i: number) => {
                const Icon = ICONE(e.acao);
                const detalhe = fmtDetalhe(e.detalhe);
                return (
                  <div key={i} className="grid grid-cols-[34px_minmax(0,1fr)] gap-3 border-b border-border/55 px-5 py-3.5 last:border-b-0">
                    <div className="flex h-[34px] w-[34px] items-center justify-center rounded-lg bg-secondary">
                      <Icon className="h-4 w-4 text-muted-foreground" />
                    </div>
                    <div className="min-w-0">
                      <div className="text-sm font-medium">{e.acao}</div>
                      {detalhe && <div className="mt-1 text-[13px] font-light text-muted-foreground">{detalhe}</div>}
                      <div className="mt-1 font-mono text-xs text-muted-foreground/80">{e.ator} · {dt(e.em)}</div>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}
