import { Mark } from "@/components/Logo";
import { LogIn, ArrowRight, ShieldCheck, Cpu, PlugZap, RotateCcw } from "lucide-react";

/* Landing de pouso (marketing) — superfície dark de "sala de controle" de
   videotelemetria, independente do tema do portal. CTA principal: entrar. */
export function Landing({ onEntrar, onCadastrar }: { onEntrar: () => void; onCadastrar: () => void }) {
  return (
    <div className="min-h-screen bg-[#0A0C16] text-[#E9ECFB]"
         style={{ fontFamily: '"Sora", ui-sans-serif, system-ui, sans-serif' }}>
      {/* brilho ambiente */}
      <div aria-hidden className="pointer-events-none fixed inset-0 overflow-hidden">
        <div className="absolute -top-40 left-1/2 h-[520px] w-[820px] -translate-x-1/2 rounded-full"
             style={{ background: "radial-gradient(closest-side, rgba(79,212,232,0.16), transparent)" }} />
      </div>

      <div className="relative mx-auto max-w-[1120px] px-6">
        {/* header */}
        <header className="flex items-center justify-between py-6">
          <div className="flex items-center gap-2.5">
            <span className="text-[#4FD4E8]"><Mark size={30} /></span>
            <span className="flex flex-col text-xs font-semibold uppercase leading-none tracking-[-0.02em]">
              <span>DATA</span><span className="mt-0.5 text-[#4FD4E8]">VISION</span>
            </span>
          </div>
          <button onClick={onEntrar}
            className="inline-flex items-center gap-2 rounded-lg border border-white/12 bg-white/[0.04] px-4 py-2 text-sm font-medium transition-colors hover:bg-white/[0.08]">
            <LogIn className="h-4 w-4" /> Entrar
          </button>
        </header>

        {/* hero */}
        <section className="grid items-center gap-10 py-14 md:grid-cols-[1.05fr_0.95fr] md:py-20">
          <div className="animate-fade-up">
            <div className="mb-5 inline-flex items-center gap-2 rounded-full border border-[#4FD4E8]/25 bg-[#4FD4E8]/[0.08] px-3 py-1 text-[12px] font-medium text-[#8fe6f2]">
              <span className="h-1.5 w-1.5 rounded-full bg-[#4FD4E8]" /> Computação visual em nuvem
            </div>
            <h1 className="text-[40px] font-semibold leading-[1.05] tracking-tight md:text-[54px]"
                style={{ textWrap: "balance" as any }}>
              A IA que <span className="text-[#4FD4E8]">enxerga a sua frota</span> — e devolve a análise no seu endpoint.
            </h1>
            <p className="mt-5 max-w-[56ch] text-[16px] font-light leading-relaxed text-[#9AA0C4]">
              A DataVision é uma empresa de <span className="text-[#E9ECFB]">computação visual em nuvem</span>.
              Aplicamos IA de visão aos vídeos das câmeras embarcadas para analisar o
              <span className="text-[#E9ECFB]"> comportamento do motorista</span> — sonolência, distração, celular —
              e o uso de EPI, devolvendo a análise em um endpoint: YUV (parceira homologada),
              seu sistema ou automações.
            </p>
            <div className="mt-8 flex flex-wrap items-center gap-3">
              <button onClick={onEntrar}
                className="inline-flex items-center gap-2 rounded-lg bg-[#4FD4E8] px-5 py-3 text-sm font-semibold text-[#062028] transition-transform hover:scale-[1.02]">
                Entrar no sistema <ArrowRight className="h-4 w-4" />
              </button>
              <button onClick={onCadastrar}
                className="inline-flex items-center gap-2 rounded-lg border border-white/12 px-5 py-3 text-sm font-medium text-[#E9ECFB] hover:bg-white/[0.05]">
                Cadastrar empresa
              </button>
            </div>
          </div>

          {/* painel de pipeline (o "produto" em uma olhada) */}
          <div className="animate-fade-up rounded-2xl border border-white/10 bg-white/[0.03] p-5 backdrop-blur">
            <div className="mb-3 flex items-center justify-between text-[11px] uppercase tracking-wide text-[#7C82A8]">
              <span>pipeline</span><span className="font-mono text-[#4FD4E8]">ao vivo</span>
            </div>
            <PipelineDemo />
          </div>
        </section>

        {/* como funciona */}
        <section className="grid gap-4 border-t border-white/8 py-14 sm:grid-cols-2 lg:grid-cols-4">
          {[
            { i: <RotateCcw />, t: "Recebe", d: "Data Push da YUV: alarme + mídia + ocorrência, com ack em ≤ 3 s." },
            { i: <Cpu />, t: "Analisa", d: "Comportamento do motorista e EPI: pré-filtro de visão próprio → VLM confirma o que restar." },
            { i: <ShieldCheck />, t: "Decide", d: "Confirmado, rejeitado ou incerto — com evidência e revisão humana." },
            { i: <PlugZap />, t: "Devolve em endpoint", d: "A análise volta a um endpoint — YUV (parceira homologada), seu sistema ou automações (n8n · Make · Zapier · e-mail)." },
          ].map((c, k) => (
            <div key={k} className="rounded-xl border border-white/10 bg-white/[0.02] p-5">
              <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-[#4FD4E8]/10 text-[#4FD4E8] [&_svg]:h-[18px] [&_svg]:w-[18px]">{c.i}</div>
              <div className="mt-3 text-[15px] font-semibold">{c.t}</div>
              <p className="mt-1.5 text-[13.5px] font-light leading-relaxed text-[#9AA0C4]">{c.d}</p>
            </div>
          ))}
        </section>

        {/* detecções */}
        <section className="border-t border-white/8 py-14">
          <h2 className="text-2xl font-semibold tracking-tight">Comportamento do motorista — e além</h2>
          <p className="mt-2 max-w-[62ch] text-[15px] font-light text-[#9AA0C4]">
            Gestão de frotas é onde a computação visual da DataVision mais entrega: monitoramento
            do motorista (DMS) e EPI, com regras por grupo de veículos — sem deploy. E vamos além:
            <span className="text-[#E9ECFB]"> treinamos modelos personalizados</span> para o que a sua operação precisa detectar.
          </p>
          <div className="mt-6 flex flex-wrap gap-2.5">
            {[["DMS", "Sonolência"], ["DMS", "Distração"], ["DMS", "Celular"], ["DMS", "Passageiro"],
              ["EPI", "Capacete"], ["EPI", "Óculos"], ["EPI", "Cinto"]].map(([g, n], k) => (
              <span key={k} className="inline-flex items-center gap-2 rounded-lg border border-white/10 bg-white/[0.03] px-3 py-2 text-[13.5px]">
                <span className="font-mono text-[11px] text-[#4FD4E8]">{g}</span>
                <span className="h-3 w-px bg-white/15" />{n}
              </span>
            ))}
          </div>
        </section>

        {/* diferenciais */}
        <section className="grid gap-4 border-t border-white/8 py-14 md:grid-cols-3">
          {[
            { t: "Menos analista humano", v: "a IA revisa", d: "Pare de pagar equipe para assistir vídeo. A IA filtra tudo; sua gente só olha o caso que importa." },
            { t: "Menos risco de operação", v: "aja na hora", d: "Infração confirmada com evidência no momento do alerta — decisão antes do incidente, não depois." },
            { t: "Modelos personalizados", v: "sob medida", d: "Além de EPI/DMS, treinamos detecções específicas da sua operação e frota." },
          ].map((c, k) => (
            <div key={k} className="rounded-xl border border-white/10 bg-white/[0.02] p-5">
              <div className="text-[12px] uppercase tracking-wide text-[#7C82A8]">{c.t}</div>
              <div className="mt-1 text-[24px] font-semibold text-[#4FD4E8]">{c.v}</div>
              <p className="mt-1.5 text-[13.5px] font-light leading-relaxed text-[#9AA0C4]">{c.d}</p>
            </div>
          ))}
        </section>

        {/* cta final */}
        <section className="my-8 overflow-hidden rounded-2xl border border-[#4FD4E8]/20 bg-gradient-to-br from-[#4FD4E8]/[0.10] to-transparent p-8 text-center md:p-12">
          <h2 className="text-2xl font-semibold tracking-tight md:text-3xl" style={{ textWrap: "balance" as any }}>
            Pronto para transformar detecção em ação?
          </h2>
          <p className="mx-auto mt-3 max-w-[52ch] text-[15px] font-light text-[#9AA0C4]">
            Entre no portal da sua empresa ou cadastre uma nova para conectar a YUV.
          </p>
          <div className="mt-6 flex flex-wrap justify-center gap-3">
            <button onClick={onEntrar}
              className="inline-flex items-center gap-2 rounded-lg bg-[#4FD4E8] px-5 py-3 text-sm font-semibold text-[#062028] transition-transform hover:scale-[1.02]">
              <LogIn className="h-4 w-4" /> Entrar
            </button>
            <button onClick={onCadastrar}
              className="inline-flex items-center gap-2 rounded-lg border border-white/15 px-5 py-3 text-sm font-medium hover:bg-white/[0.05]">
              Cadastrar empresa
            </button>
          </div>
        </section>

        <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-white/8 py-8 text-[13px] text-[#7C82A8]">
          <span>DataVision · computação visual em nuvem</span>
          <span className="font-mono">frotas · comportamento do motorista · EPI</span>
        </footer>
      </div>
    </div>
  );
}

/* Mini-demo do veredito — dado de máquina em mono, cor semântica pelo resultado. */
function PipelineDemo() {
  const linhas = [
    { imei: "8692470602", det: "capacete", ver: "infração", cor: "#F87171", conf: "0.97" },
    { imei: "8692470602", det: "óculos", ver: "conforme", cor: "#34D399", conf: "0.91" },
    { imei: "8692470602", det: "cinto", ver: "conforme", cor: "#34D399", conf: "0.88" },
  ];
  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center justify-between rounded-lg border border-white/10 bg-black/20 px-3 py-2 font-mono text-[11px] text-[#7C82A8]">
        <span>occurrenceId 154872</span><span>gate 13:06:48</span>
      </div>
      {linhas.map((l, k) => (
        <div key={k} className="flex items-center gap-3 rounded-lg border border-white/10 bg-black/20 px-3 py-2.5">
          <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: l.cor }} />
          <span className="text-[13.5px] font-medium capitalize">{l.det}</span>
          <span className="ml-auto text-[12px] font-medium" style={{ color: l.cor }}>{l.ver}</span>
          <span className="font-mono text-[11px] text-[#7C82A8]">{l.conf}</span>
        </div>
      ))}
      <div className="mt-1 flex items-center justify-between rounded-lg border border-[#4FD4E8]/20 bg-[#4FD4E8]/[0.06] px-3 py-2.5">
        <span className="text-[13px] font-semibold text-[#8fe6f2]">→ análise devolvida no endpoint</span>
        <span className="font-mono text-[11px] text-[#4FD4E8]">POST 200</span>
      </div>
    </div>
  );
}
