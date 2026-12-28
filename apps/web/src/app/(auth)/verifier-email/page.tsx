"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import {
  Button,
  ErrorAlert,
  Field,
  PasswordInput,
  useSubmit,
} from "@/components/ui";
import { api } from "@/lib/client";
import { useT } from "@/lib/i18n/client";

export default function VerifyEmailPage() {
  const token = useSearchParams().get("token") ?? "";
  const { pending, error, run } = useSubmit();
  const { t } = useT();
  const [done, setDone] = useState(false);
  return (
    <>
      <h1 className="mb-6 text-2xl font-semibold">
        {t("Confirmer votre adresse e-mail")}
      </h1>
      {done ? (
        <p role="status">
          {t("Adresse confirmée.")}{" "}
          <Link className="text-primary underline" href="/connexion">
            {t("Se connecter")}
          </Link>
        </p>
      ) : (
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            const password = new FormData(e.currentTarget).get("password");
            void run(async () => {
              await api("/auth/verify-email", {
                method: "POST",
                body: { token, password },
              });
              setDone(true);
            });
          }}
        >
          <ErrorAlert error={error} />
          {/* Le mot de passe prouve que l'inscription vient bien du titulaire de l'adresse. */}
          <Field
            label={t("Mot de passe")}
            hint={t("Celui que vous avez choisi à l'inscription.")}
          >
            {(p) => (
              <PasswordInput
                {...p}
                name="password"
                autoComplete="current-password"
                required
                maxLength={128}
              />
            )}
          </Field>
          <Button type="submit" disabled={pending || !token}>
            {t("Confirmer mon adresse")}
          </Button>
          {!token && (
            <p className="text-danger">
              {t("Le lien est incomplet : ouvrez-le à nouveau depuis l'e-mail.")}
            </p>
          )}
          <Link
            className="text-sm text-primary underline"
            href="/mot-de-passe-oublie"
          >
            {t("Mot de passe oublié ?")}
          </Link>
        </form>
      )}
    </>
  );
}
