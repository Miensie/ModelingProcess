"use client";

import { useState } from "react";
import {
  Button,
  ErrorAlert,
  Field,
  Loading,
  Panel,
  inputClass,
  useSubmit,
} from "@/components/ui";
import { api, useResource } from "@/lib/client";
import { useT } from "@/lib/i18n/client";
import { msg } from "@/lib/i18n/core";
import type { Me, Member, Role } from "@/lib/types";

const ROLES: Record<Role, string> = {
  owner: msg("Propriétaire"),
  admin: msg("Administrateur"),
  engineer: msg("Ingénieur"),
  analyst: msg("Analyste"),
  viewer: msg("Lecteur"),
};

// Mêmes droits que ROLE_PERMISSIONS (apps/api, security.py), qui reste l'arbitre.
const RIGHTS: [Role, string][] = [
  ["owner", msg("tous les droits, dont le nom de l'organisation et les propriétaires")],
  ["admin", msg("gère les membres, modifie les études et lance les calculs")],
  ["engineer", msg("modifie les projets et les études, lance les calculs")],
  ["analyst", msg("consulte et lance les calculs")],
  ["viewer", msg("consulte seulement")],
];

const INVITABLE: Role[] = ["engineer", "analyst", "viewer", "admin"];

export default function TeamPage() {
  const { t } = useT();
  const { data: me, error } = useResource<Me>("/me");
  const active = me?.memberships.find(
    (m) => m.organization_id === me.active_organization_id,
  );
  return (
    <div className="flex max-w-5xl flex-col gap-6">
      <h1 className="text-3xl font-semibold text-balance">{t("Équipe")}</h1>
      <ErrorAlert error={error} />
      {!me && !error && <Loading />}
      {me && !active && (
        <p>{t("Vous n'avez pas d'organisation active : choisissez-en une.")}</p>
      )}
      {me && (me.memberships.length > 1 || !active) && <Switch me={me} />}
      {me && active && (
        <Organization me={me} role={active.role} name={active.organization_name} />
      )}
    </div>
  );
}

/** L'organisation active change tout l'espace connecté : la page est rechargée. */
function Switch({ me }: { me: Me }) {
  const { t } = useT();
  const { pending, error, run } = useSubmit();
  return (
    <Panel title={t("Changer d'organisation")}>
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          void run(async () => {
            await api("/me/active-organization", {
              method: "POST",
              body: { organization_id: f.get("organization") },
            });
            window.location.reload();
          });
        }}
      >
        <div className="min-w-60">
          <Field label={t("Organisation active")}>
            {(p) => (
              <select
                {...p}
                name="organization"
                className={inputClass}
                defaultValue={me.active_organization_id ?? undefined}
              >
                {me.memberships.map((m) => (
                  <option key={m.organization_id} value={m.organization_id}>
                    {m.organization_name} ({t(ROLES[m.role])})
                  </option>
                ))}
              </select>
            )}
          </Field>
        </div>
        <Button type="submit" variant="secondary" disabled={pending}>
          {t("Changer")}
        </Button>
        <ErrorAlert error={error} />
      </form>
    </Panel>
  );
}

function Organization({ me, role, name }: { me: Me; role: Role; name: string }) {
  const { t } = useT();
  const { data: members, error: loadError, reload } =
    useResource<Member[]>("/organization/members");
  const { pending, error, run } = useSubmit();
  const manager = role === "owner" || role === "admin";

  function remove(m: Member) {
    const self = m.user_id === me.id;
    const question = self
      ? t("Quitter {name} ? Vous n'aurez plus accès à ses projets.", { name })
      : t("Retirer {name} de l'organisation ? Cette personne perd l'accès aussitôt.", {
          name: m.name,
        });
    if (!window.confirm(question)) return;
    void run(async () => {
      await api(`/organization/members/${m.user_id}`, { method: "DELETE" });
      if (self) window.location.reload();
      else await reload();
    });
  }

  return (
    <>
      {role === "owner" && <Rename name={name} />}
      <Panel title={t("Membres de {name}", { name })}>
        <ErrorAlert error={loadError ?? error} />
        {!members && !loadError && <Loading />}
        <ul className="divide-y divide-border-subtle">
          {members?.map((m) => {
            // Seul un propriétaire touche au rôle d'un propriétaire.
            const editable = manager && (m.role !== "owner" || role === "owner");
            return (
              <li
                key={m.user_id}
                className="flex flex-wrap items-center justify-between gap-3 py-3"
              >
                <div className="min-w-0">
                  <p className="font-medium">
                    {m.name}
                    {m.user_id === me.id && ` (${t("vous")})`}
                  </p>
                  <p className="break-all text-sm text-text-muted">{m.email}</p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {editable ? (
                    <form
                      key={m.role}
                      className="flex items-center gap-2"
                      onSubmit={(e) => {
                        e.preventDefault();
                        const next = new FormData(e.currentTarget).get("role");
                        void run(async () => {
                          await api(`/organization/members/${m.user_id}`, {
                            method: "PATCH",
                            body: { role: next },
                          });
                          // Son propre rôle change aussi ce que la page permet.
                          if (m.user_id === me.id) window.location.reload();
                          else await reload();
                        });
                      }}
                    >
                      <select
                        name="role"
                        aria-label={t("Rôle de {name}", { name: m.name })}
                        className={inputClass}
                        defaultValue={m.role}
                      >
                        {(Object.keys(ROLES) as Role[])
                          .filter((r) => r !== "owner" || role === "owner")
                          .map((r) => (
                            <option key={r} value={r}>
                              {t(ROLES[r])}
                            </option>
                          ))}
                      </select>
                      <Button
                        type="submit"
                        variant="secondary"
                        disabled={pending}
                        aria-label={t("Enregistrer le rôle de {name}", { name: m.name })}
                      >
                        {t("Enregistrer")}
                      </Button>
                    </form>
                  ) : (
                    <span>{t(ROLES[m.role])}</span>
                  )}
                  {m.user_id === me.id ? (
                    <Button variant="secondary" disabled={pending} onClick={() => remove(m)}>
                      {t("Quitter")}
                    </Button>
                  ) : (
                    editable && (
                      <Button
                        variant="secondary"
                        disabled={pending}
                        aria-label={t("Retirer {name}", { name: m.name })}
                        onClick={() => remove(m)}
                      >
                        {t("Retirer")}
                      </Button>
                    )
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      </Panel>
      {manager && <Invite />}
      <Panel title={t("Ce que chaque rôle permet")}>
        <dl className="grid gap-x-4 gap-y-1 sm:grid-cols-[auto_1fr]">
          {RIGHTS.map(([r, text]) => (
            <div key={r} className="contents">
              <dt className="font-medium">{t(ROLES[r])}</dt>
              <dd className="mb-2 sm:mb-0">{t(text)}</dd>
            </div>
          ))}
        </dl>
      </Panel>
    </>
  );
}

function Rename({ name }: { name: string }) {
  const { t } = useT();
  const { pending, error, run } = useSubmit();
  return (
    <Panel title={t("Organisation")}>
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          void run(async () => {
            await api("/organization", { method: "PATCH", body: { name: f.get("name") } });
            window.location.reload(); // le nom figure aussi dans l'en-tête
          });
        }}
      >
        <div className="min-w-60">
          <Field label={t("Nom de l'organisation")}>
            {(p) => (
              <input
                {...p}
                name="name"
                required
                maxLength={200}
                defaultValue={name}
                className={inputClass}
              />
            )}
          </Field>
        </div>
        <Button type="submit" variant="secondary" disabled={pending}>
          {t("Renommer")}
        </Button>
        <ErrorAlert error={error} />
      </form>
    </Panel>
  );
}

function Invite() {
  const { t } = useT();
  const { pending, error, run } = useSubmit();
  const [sentTo, setSentTo] = useState<string | null>(null);
  return (
    <Panel title={t("Inviter une personne")}>
      <form
        className="grid gap-4 sm:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault();
          const form = e.currentTarget;
          const f = Object.fromEntries(new FormData(form));
          setSentTo(null);
          void run(async () => {
            await api("/organization/invitations", { method: "POST", body: f });
            form.reset();
            setSentTo(String(f.email));
          });
        }}
      >
        <div className="sm:col-span-2">
          <ErrorAlert error={error} />
          <p role="status">
            {sentTo &&
              t("Invitation envoyée à {email}. Le lien est valable 7 jours.", {
                email: sentTo,
              })}
          </p>
        </div>
        <Field label={t("Adresse e-mail")}>
          {(p) => (
            <input {...p} name="email" type="email" required className={inputClass} />
          )}
        </Field>
        <Field label={t("Rôle")}>
          {(p) => (
            <select {...p} name="role" className={inputClass}>
              {INVITABLE.map((r) => (
                <option key={r} value={r}>
                  {t(ROLES[r])}
                </option>
              ))}
            </select>
          )}
        </Field>
        <div>
          <Button type="submit" disabled={pending}>
            {t("Envoyer l'invitation")}
          </Button>
        </div>
      </form>
    </Panel>
  );
}
