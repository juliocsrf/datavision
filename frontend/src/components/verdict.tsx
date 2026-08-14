import { XCircle, CheckCircle2, UserCheck, Loader2 } from "lucide-react";
import { Badge } from "./ui/badge";
import { CORES, DETECTADO_QUANDO, estadoDeteccao } from "./DetectionOverlay";
import { ROTULOS } from "@/lib/api";

// Tinta por ESTADO do mostrador (detectado/não detectado/não visível), fundo claro.
const TOM: Record<string, { bg: string; bc: string; fg: string; dot: string; rotulo: string }> = {
  detectado: { bg: "#ECFDF3", bc: "#ABEFC6", fg: "#067647", dot: "#12B76A", rotulo: "Detectado" },
  nao_detectado: { bg: "#FEF3F2", bc: "#FECDCA", fg: "#B42318", dot: "#F04438", rotulo: "Não detectado" },
  nao_visivel: { bg: "#FFFAEB", bc: "#FEDF89", fg: "#B54708", dot: "#F79009", rotulo: "Não visível" },
};

export function VeredictoBadge({ v }: { v?: string | null }) {
  if (v === "confirmado") return <Badge variant="destructive"><XCircle /> Infração</Badge>;
  if (v === "rejeitado") return <Badge variant="success"><CheckCircle2 /> Sem infração</Badge>;
  if (v === "incerto") return <Badge variant="warning"><UserCheck /> Revisão</Badge>;
  return <Badge variant="muted"><Loader2 /> Processando</Badge>;
}

/** Chip por detecção: "<Rótulo> detectado" (verde) / "<Rótulo> não detectado" (vermelho). */
export function ItemChip({ item }: { item: { deteccao: string; veredito: string; confianca: number } }) {
  const estado = estadoDeteccao(item);
  const t = TOM[estado] || TOM.nao_visivel;
  const rot = ROTULOS[item.deteccao] || item.deteccao;
  const sufixo = estado === "detectado" ? "detectado" : estado === "nao_detectado" ? "não detectado" : "não visível";
  return (
    <span
      className="inline-flex h-6 items-center gap-1.5 whitespace-nowrap rounded-md border px-2 text-xs font-medium"
      style={{ background: t.bg, borderColor: t.bc, color: t.fg }}
      title={`${rot} · ${t.rotulo} · confiança ${item.confianca}`}
    >
      <span className="h-1.5 w-1.5 rounded-[2px]" style={{ background: t.dot }} />
      {rot} {sufixo}
    </span>
  );
}

export { TOM, CORES, DETECTADO_QUANDO, estadoDeteccao };
