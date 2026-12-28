"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Button, ErrorAlert, useSubmit } from "@/components/ui";
import { api } from "@/lib/client";
import { useT } from "@/lib/i18n/client";

export default function InvitationPage() {
  const router = useRouter();
  const token = useSearchParams().get("token") ?? "";
  const { pending, error, run } = useSubmit();
  const { t } = useT();
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-3xl font-semibold text-balance">{t("Rejoindre une organisation")}</h1>
      <p>
        {t("Acceptez l'invitation avec le compte de l'adresse qui l'a reçue. Si vous n'êtes pas connecté, la page de connexion s'ouvre d'abord.")}
      </p>
      <ErrorAlert error={error} />
      <Button
        disabled={pending || !token}
        onClick={() =>
          void run(async () => {
            // Sans session, api() ouvre la connexion, qui ramène ici.
            await api("/invitations/accept", { method: "POST", body: { token } });
            router.push("/projets");
          })
        }
      >
        {t("Accepter l'invitation")}
      </Button>
      {!token && (
        <p className="text-danger">
          {t("Le lien est incomplet : ouvrez-le à nouveau depuis l'e-mail.")}
        </p>
      )}
    </div>
  );
}
