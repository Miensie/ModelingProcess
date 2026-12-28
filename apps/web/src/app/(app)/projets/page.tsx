"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  Button,
  ErrorAlert,
  Field,
  Loading,
  Panel,
  inputClass,
  useSubmit,
} from "@/components/ui";
import { SECTORS, api, useResource } from "@/lib/client";
import type { Project } from "@/lib/types";
import { useT } from "@/lib/i18n/client";

export default function ProjectsPage() {
  const router = useRouter();
  const {
    data: projects,
    error: loadError,
    reload,
  } = useResource<Project[]>("/projects");
  const { pending, error, run } = useSubmit();
  const { t, fmtDate } = useT();
  return (
    <div className="flex max-w-7xl flex-col gap-6">
      <h1 className="text-3xl font-semibold text-balance">{t("Projets")}</h1>
      <ErrorAlert error={loadError} />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
      {projects === null && !loadError ? (
        <Loading />
      ) : projects && projects.length === 0 ? (
        <div className="rounded-[10px] border border-dashed border-border-input p-8">
          <p className="max-w-prose text-base">
            {t("Aucun projet pour l'instant. Donnez un nom au premier, puis choisissez une étude de départ déjà remplie.")}
          </p>
          <Link href="/guide" className="mt-3 inline-block text-primary underline underline-offset-2">
            {t("Suivre le guide pas à pas")}
          </Link>
        </div>
      ) : (
        <ul className="divide-y divide-border-subtle rounded-[10px] border border-border-subtle bg-surface">
          {projects?.map((p) => (
            <li
              key={p.id}
              className="p-4"
            >
              <Link
                href={`/projets/${p.id}`}
                className="text-base font-semibold text-primary underline-offset-2 hover:underline"
              >
                {p.name}
              </Link>
              <p className="text-text-muted">
                {t(SECTORS[p.sector])} · {t("modifié le {date}", { date: fmtDate(p.updated_at) })}
              </p>
              {p.description && <p className="mt-1">{p.description}</p>}
            </li>
          ))}
        </ul>
      )}
      <Panel title={t("Nouveau projet")}>
        <form
          className="grid gap-4 sm:grid-cols-2"
          onSubmit={(e) => {
            e.preventDefault();
            const form = e.currentTarget;
            const f = Object.fromEntries(new FormData(form));
            void run(async () => {
              const p = await api<Project>("/projects", {
                method: "POST",
                body: f,
              });
              form.reset();
              await reload();
              router.push(`/projets/${p.id}`);
            });
          }}
        >
          <div className="empty:hidden sm:col-span-2">
            <ErrorAlert error={error} />
          </div>
          <Field label={t("Nom du projet")}>
            {(p) => (
              <input
                {...p}
                name="name"
                required
                maxLength={200}
                className={inputClass}
              />
            )}
          </Field>
          <Field label={t("Secteur")}>
            {(p) => (
              <select
                {...p}
                name="sector"
                required
                className={inputClass}
                defaultValue="food"
              >
                {Object.entries(SECTORS).map(([value, label]) => (
                  <option key={value} value={value}>
                    {t(label)}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <div className="sm:col-span-2">
            <Field label={t("Description (facultative)")}>
              {(p) => (
                <textarea
                  {...p}
                  name="description"
                  maxLength={2000}
                  rows={2}
                  className={inputClass}
                />
              )}
            </Field>
          </div>
          <div>
            <Button type="submit" disabled={pending}>
              {t("Créer le projet")}
            </Button>
          </div>
        </form>
      </Panel>
      </div>
    </div>
  );
}
