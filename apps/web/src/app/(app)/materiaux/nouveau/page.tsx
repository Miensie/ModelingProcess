"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { MaterialForm } from "@/components/MaterialForm";
import { Breadcrumb } from "@/components/ui";
import { api } from "@/lib/client";
import { useT } from "@/lib/i18n/client";
import type { Material } from "@/lib/types";

export default function NewMaterialPage() {
  const router = useRouter();
  const { t } = useT();
  const [created, setCreated] = useState(0); // Next garde la page en mémoire : formulaire vidé après création
  return (
    <div className="flex max-w-5xl flex-col gap-6">
      <div>
        <Breadcrumb items={[{ label: t("Matériaux"), href: "/materiaux" }, { label: t("Nouvelle fiche") }]} />
        <h1 className="text-3xl font-semibold text-balance">{t("Nouvelle fiche")}</h1>
        <p className="max-w-prose text-text-muted">
          {t("La fiche est visible de votre organisation seulement. Citez pour chaque valeur l'essai, le fournisseur ou la publication d'où elle vient.")}
        </p>
      </div>
      <MaterialForm
        key={created}
        onSave={async (sheet) => {
          const m = await api<Material>("/materials", { method: "POST", body: { sheet } });
          setCreated(created + 1);
          router.push(`/materiaux/${m.id}`);
        }}
      />
    </div>
  );
}
