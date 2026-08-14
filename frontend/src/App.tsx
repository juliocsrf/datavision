import { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { Overview } from "@/pages/Overview";
import { Resultados } from "@/pages/Resultados";
import { CaseDetail } from "@/pages/CaseDetail";
import { Regras } from "@/pages/Regras";
import { Grupos } from "@/pages/Grupos";
import { Modelos } from "@/pages/Modelos";
import { Integracao } from "@/pages/Integracao";
import { LogYuv } from "@/pages/LogYuv";
import { Revisao } from "@/pages/Revisao";
import { Qualidade } from "@/pages/Qualidade";
import { Auditoria } from "@/pages/Auditoria";
import { Automacoes } from "@/pages/Automacoes";
import { Empresa } from "@/pages/Empresa";
import { Faturamento } from "@/pages/Faturamento";
import { Monitoramento } from "@/pages/Monitoramento";
import { Admin } from "@/pages/Admin";
import { Auth } from "@/pages/Auth";
import { Landing } from "@/pages/Landing";
import { token } from "@/lib/api";

function useHash() {
  const [hash, setHash] = useState(location.hash.replace("#", ""));
  useEffect(() => {
    const on = () => setHash(location.hash.replace("#", ""));
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return hash;
}

export default function App() {
  const [autenticado, setAutenticado] = useState(!!token.get());
  const [authView, setAuthView] = useState<null | "login" | "signup">(null);
  const hash = useHash();
  const [view, arg] = hash.split("/");

  if (!autenticado) {
    if (authView) {
      return <Auth modoInicial={authView} onVoltar={() => setAuthView(null)}
                   onAuth={() => setAutenticado(true)} />;
    }
    return <Landing onEntrar={() => setAuthView("login")} onCadastrar={() => setAuthView("signup")} />;
  }

  let page: React.ReactNode;
  if (view === "caso" && arg) page = <CaseDetail id={arg} />;
  else if (view === "resultados") page = <Resultados />;
  else if (view === "regras") page = <Regras />;
  else if (view === "grupos") page = <Grupos />;
  else if (view === "automacoes") page = <Automacoes />;
  else if (view === "modelos") page = <Modelos />;
  else if (view === "integracao") page = <Integracao />;
  else if (view === "log-yuv") page = <LogYuv />;
  else if (view === "revisao") page = <Revisao />;
  else if (view === "qualidade") page = <Qualidade />;
  else if (view === "auditoria") page = <Auditoria />;
  else if (view === "empresa") page = <Empresa />;
  else if (view === "faturamento") page = <Faturamento />;
  else if (view === "monitoramento") page = <Monitoramento />;
  else if (view === "admin") page = <Admin />;
  else page = <Overview />;

  const navView = view === "caso" ? "resultados" : view;
  return <AppShell view={navView}>{page}</AppShell>;
}
