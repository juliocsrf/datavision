import { useState } from "react";
import { LogIn, UserPlus, ShieldCheck, ArrowLeft } from "lucide-react";
import { authApi, token } from "@/lib/api";
import { Logo } from "@/components/Logo";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export function Auth({ onAuth, onVoltar, modoInicial = "login" }:
  { onAuth: () => void; onVoltar?: () => void; modoInicial?: "login" | "signup" }) {
  const [modo, setModo] = useState<"login" | "signup">(modoInicial);
  const [empresa, setEmpresa] = useState("");
  const [nome, setNome] = useState("");
  const [email, setEmail] = useState("");
  const [senha, setSenha] = useState("");
  const [erro, setErro] = useState("");
  const [carregando, setCarregando] = useState(false);

  const enviar = async () => {
    setErro(""); setCarregando(true);
    try {
      const r = modo === "login"
        ? await authApi.login({ email, senha })
        : await authApi.signup({ empresa, nome, email, senha });
      token.set(r.token);
      onAuth();
    } catch (e: any) {
      setErro(e.message || "falha");
    } finally {
      setCarregando(false);
    }
  };

  const campo = (v: string) => v.trim().length > 0;
  const valido = campo(email) && senha.length >= 8 && (modo === "login" || campo(empresa));

  return (
    <div className="flex min-h-screen items-center justify-center bg-background p-6">
      <div className="w-full max-w-[420px]">
        {onVoltar && (
          <button onClick={onVoltar}
            className="mb-4 inline-flex items-center gap-1.5 text-[13px] text-muted-foreground hover:text-foreground">
            <ArrowLeft className="h-4 w-4" /> Voltar
          </button>
        )}
        <div className="mb-8 flex justify-center"><Logo /></div>
        <Card className="p-7">
          <h1 className="text-[22px] font-semibold">
            {modo === "login" ? "Entrar" : "Criar conta da empresa"}
          </h1>
          <p className="mt-1.5 text-sm font-light text-muted-foreground">
            {modo === "login"
              ? "Acesse o portal da sua empresa."
              : "Cadastre sua empresa para conectar a YUV e receber as análises."}
          </p>

          <div className="mt-6 flex flex-col gap-3">
            {modo === "signup" && (
              <>
                <Campo label="Empresa">
                  <Input value={empresa} onChange={(e) => setEmpresa(e.target.value)} placeholder="Nome da empresa" />
                </Campo>
                <Campo label="Seu nome">
                  <Input value={nome} onChange={(e) => setNome(e.target.value)} placeholder="Opcional" />
                </Campo>
              </>
            )}
            <Campo label="E-mail">
              <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)}
                     placeholder="voce@empresa.com" autoComplete="username" />
            </Campo>
            <Campo label="Senha">
              <Input type="password" value={senha} onChange={(e) => setSenha(e.target.value)}
                     placeholder="Mínimo 8 caracteres" autoComplete="current-password"
                     onKeyDown={(e) => e.key === "Enter" && valido && enviar()} />
            </Campo>

            {erro && (
              <div className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-[13px] text-destructive">
                {erro}
              </div>
            )}

            <Button className="mt-1 w-full" disabled={!valido || carregando} onClick={enviar}>
              {modo === "login" ? <LogIn /> : <UserPlus />}
              {carregando ? "…" : modo === "login" ? "Entrar" : "Criar conta"}
            </Button>
          </div>

          <div className="mt-5 text-center text-[13px] text-muted-foreground">
            {modo === "login" ? "Ainda não tem conta? " : "Já tem conta? "}
            <button className="font-medium text-primary hover:underline"
                    onClick={() => { setErro(""); setModo(modo === "login" ? "signup" : "login"); }}>
              {modo === "login" ? "Cadastrar empresa" : "Entrar"}
            </button>
          </div>
        </Card>
        <div className="mt-5 flex items-center justify-center gap-1.5 text-[12px] text-muted-foreground/70">
          <ShieldCheck className="h-3.5 w-3.5" /> multi-tenant · dados isolados por empresa
        </div>
      </div>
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
