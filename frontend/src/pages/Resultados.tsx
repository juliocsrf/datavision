import { useEffect, useState } from "react";
import { Download } from "lucide-react";
import { api, dt } from "@/lib/api";
import { PageHeader } from "@/components/AppShell";
import { Card, CardFooter } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ItemChip, VeredictoBadge } from "@/components/verdict";
import { cn } from "@/lib/utils";

const FILTROS = [
  { v: "todas", label: "Todas" },
  { v: "capacete", label: "Capacete" },
  { v: "oculos", label: "Óculos" },
  { v: "cinto", label: "Cinto" },
];

export function Resultados() {
  const [casos, setCasos] = useState<any[]>([]);
  const [det, setDet] = useState("todas");
  const [q, setQ] = useState("");
  const [loading, setLoading] = useState(true);

  const load = () => {
    setLoading(true);
    api.casos({ visibilidade: "feed", deteccao: det === "todas" ? "" : det, q })
      .then(setCasos)
      .finally(() => setLoading(false));
  };
  useEffect(() => { load(); }, [det]);

  return (
    <div>
      <PageHeader
        title="Resultados"
        desc="Infrações de EPI confirmadas pela análise. Casos rejeitados ficam em Auditoria; incertos, em Revisão."
      />

      {/* Filtro por detecção como segmentos — mais legível que um select fechado */}
      <div className="mb-5 flex flex-wrap items-center gap-2.5">
        {FILTROS.map((f) => (
          <button
            key={f.v}
            onClick={() => setDet(f.v)}
            className={cn(
              "h-9 rounded-lg border px-3.5 text-sm transition-colors",
              det === f.v
                ? "border-foreground bg-foreground font-semibold text-background"
                : "border-border bg-card text-muted-foreground hover:bg-secondary hover:text-foreground"
            )}
          >
            {f.label}
          </button>
        ))}
        <div className="flex-1" />
        <Input
          className="h-9 w-64"
          placeholder="Placa, IMEI ou motorista"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && load()}
        />
        <Button variant="secondary" size="sm" className="h-9"><Download /> Exportar CSV</Button>
      </div>

      <Card className="overflow-hidden">
        {loading ? (
          <div className="p-12 text-center text-sm font-light text-muted-foreground">carregando…</div>
        ) : casos.length === 0 ? (
          <div className="p-14 text-center text-sm font-light text-muted-foreground">
            Nenhuma infração confirmada com esse filtro.
          </div>
        ) : (
          <>
            <Table className="min-w-[880px]">
              <TableHeader>
                <TableRow>
                  <TableHead>Quando</TableHead>
                  <TableHead>Veículo</TableHead>
                  <TableHead>Motorista</TableHead>
                  <TableHead>Itens de EPI</TableHead>
                  <TableHead>Veredito</TableHead>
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
                      <div className="mt-0.5 font-mono text-[11px] text-muted-foreground/80">{c.imei}</div>
                      {c.alerta_camera?.nome && (
                        <div className="mt-1 inline-flex rounded border border-border bg-secondary px-1.5 py-0.5 text-[11px] text-muted-foreground">
                          alerta: {c.alerta_camera.nome}
                        </div>
                      )}
                    </TableCell>
                    <TableCell>{c.motorista || "—"}</TableCell>
                    <TableCell>
                      <div className="flex flex-wrap gap-1.5">
                        {(c.resultados || []).map((r: any, i: number) => <ItemChip key={i} item={r} />)}
                      </div>
                    </TableCell>
                    <TableCell><VeredictoBadge v={c.veredito} /></TableCell>
                    <TableCell className="text-right font-mono text-[13px] font-medium text-foreground">
                      {c.confianca ?? "—"}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            <CardFooter>
              <span className="text-[13px] font-light text-muted-foreground">
                {casos.length} caso(s) com esse filtro
              </span>
            </CardFooter>
          </>
        )}
      </Card>
    </div>
  );
}
