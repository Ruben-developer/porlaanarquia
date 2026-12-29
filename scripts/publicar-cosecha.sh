#!/usr/bin/env bash
# Publica solo los cambios de la cosecha automática en datos/ encima de main,
# sin arrastrar el resto de develop (por ejemplo, secciones todavía en beta).
#
#   scripts/publicar-cosecha.sh "cosecha: extractos anarquistas del AAAA-MM-DD"
#   scripts/publicar-cosecha.sh --solo-pr "mensaje"   # abre el PR y se detiene
#
# Toma los cambios sin commitear de los JSON que alimenta la cosecha
# (noticias, recortes y comunicados), los aplica en un worktree temporal
# creado desde origin/main, valida, abre el PR a main, espera el CI, mergea,
# espera el deploy de Cloudflare Workers y la sincronización main → develop.
# Al terminar elimina el worktree y deja la rama develop local al día cuando
# es seguro hacerlo.

set -euo pipefail

raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$raiz"

solo_pr=false
if [[ "${1:-}" == "--solo-pr" ]]; then
  solo_pr=true
  shift
fi

mensaje="${*:-}"
if [[ -z "$mensaje" ]]; then
  echo "Uso: scripts/publicar-cosecha.sh [--solo-pr] \"mensaje del commit\"" >&2
  exit 1
fi

titulo="$(printf '%s' "$mensaje" | head -n 1)"
cuerpo="$(printf '%s' "$mensaje" | tail -n +2)"

paso() { printf '\n\033[1m%s\033[0m\n' "$*"; }
aviso() { printf '  %s\n' "$*"; }
morir() { printf '\n\033[31m✗ %s\033[0m\n' "$*" >&2; exit 1; }

for bin in git gh node; do
  command -v "$bin" >/dev/null || morir "falta $bin en el PATH"
done

archivos=(datos/noticias.json datos/recortes.json datos/comunicados.json)

paso "1/7 · Buscando cambios de cosecha en datos/"
git fetch -q origin

cambiados=()
for archivo in "${archivos[@]}"; do
  if ! git diff --quiet HEAD -- "$archivo"; then
    cambiados+=("$archivo")
  fi
done

if ((${#cambiados[@]} == 0)); then
  aviso "no hay cambios sin commitear en ${archivos[*]}"
  exit 0
fi

patch="$(mktemp "${TMPDIR:-/tmp}/cosecha-XXXXXX.patch")"
tmp="$(mktemp -d "${TMPDIR:-/tmp}/porlaanarquia-cosecha-XXXXXX")"
limpiar() {
  cd "$raiz" 2>/dev/null || true
  if [[ -d "$tmp" ]]; then
    git worktree remove --force "$tmp" >/dev/null 2>&1 || rm -rf "$tmp"
  fi
  rm -f "$patch"
}
trap limpiar EXIT

git diff HEAD -- "${cambiados[@]}" > "$patch"
[[ -s "$patch" ]] || morir "el diff de la cosecha quedó vacío"
aviso "cambios detectados: ${cambiados[*]}"

paso "2/7 · Preparando un worktree limpio desde origin/main"
git worktree add --detach -q "$tmp" origin/main
cd "$tmp"

if ! git apply --3way "$patch"; then
  morir "los cambios de cosecha no se pudieron aplicar sobre main; revisa conflictos"
fi

git add -- "${cambiados[@]}"
if git diff --cached --quiet; then
  aviso "main ya contiene esos cambios; no hay nada que publicar"
  exit 0
fi

node scripts/validar.mjs
node --check app.js
node --check markdown.js
aviso "datos y JavaScript en orden"

git commit -q -m "$mensaje"
commit="$(git rev-parse --short HEAD)"
aviso "commit $commit solo con ${cambiados[*]}"

paso "3/7 · Subiendo la rama de cosecha"
rama="cosecha/auto-$(date +%Y%m%d-%H%M%S)"
git push -q origin "HEAD:refs/heads/$rama"
aviso "rama $rama subida"

paso "4/7 · Abriendo el PR a main"
args=(--base main --head "$rama" --title "$titulo")
if [[ -n "$cuerpo" ]]; then
  args+=(--body "$cuerpo")
else
  args+=(--body "Publicación automática de la cosecha. Solo incluye cambios en ${cambiados[*]}.")
fi
pr_url="$(gh pr create "${args[@]}")"
pr="${pr_url##*/}"
aviso "PR #$pr creado"

paso "5/7 · Esperando el CI"
for _ in $(seq 1 30); do
  [[ -n "$(gh pr checks "$pr" 2>/dev/null || true)" ]] && break
  sleep 4
done
if ! gh pr checks "$pr" --watch --interval 10; then
  morir "el CI falló; el PR #$pr queda abierto para revisarlo"
fi

if [[ "$solo_pr" == true ]]; then
  aviso "PR #$pr listo y validado; no se mergeó (--solo-pr)"
  gh pr view "$pr" --json url -q .url
  exit 0
fi

paso "6/7 · Mergeando y publicando"
gh pr merge "$pr" --merge --delete-branch=false >/dev/null
merge_sha="$(gh pr view "$pr" --json mergeCommit -q .mergeCommit.oid)"
aviso "merge $merge_sha"
git push -q origin --delete "$rama" >/dev/null 2>&1 || true

# El workflow "Deploy prod (Cloudflare Workers)" despliega al mergear en main.
deploy=""
for _ in $(seq 1 60); do
  deploy="$(gh run list --workflow deploy-workers.yml --branch main --limit 1 \
    --json headSha,status,conclusion \
    -q '.[0] | "\(.status) \(.conclusion // "-") \(.headSha)"' 2>/dev/null || true)"
  [[ "$deploy" == "completed success $merge_sha" ]] && break
  sleep 8
done
if [[ "$deploy" == "completed success $merge_sha" ]]; then
  aviso "Workers desplegado"
else
  aviso "aviso: el deploy de Workers aún no reporta $merge_sha (revisa en un minuto)"
fi

paso "7/7 · Sincronizando y limpiando"
sync_ok=false
for _ in $(seq 1 60); do
  git fetch -q origin main develop
  if git merge-base --is-ancestor origin/main origin/develop; then
    sync_ok=true
    aviso "develop sincronizada con main"
    break
  fi
  sleep 5
done

cd "$raiz"
git fetch -q origin develop

rama_actual="$(git branch --show-current)"
if [[ "$sync_ok" == true && "$rama_actual" == "develop" ]] \
  && git merge-base --is-ancestor HEAD origin/develop; then
  solo_cosecha=true
  while IFS= read -r linea; do
    [[ -z "$linea" ]] && continue
    ruta="${linea:3}"
    permitido=false
    for archivo in "${archivos[@]}"; do
      [[ "$ruta" == "$archivo" ]] && permitido=true
    done
    if [[ "$permitido" != true ]]; then
      solo_cosecha=false
      break
    fi
  done < <(git status --porcelain --untracked-files=all)

  if [[ "$solo_cosecha" == true ]]; then
    git reset --hard -q origin/develop
    aviso "develop local actualizada con origin/develop y árbol limpio"
  else
    aviso "aviso: hay otros cambios locales; develop local no se tocó"
  fi
elif [[ "$sync_ok" == true && "$rama_actual" != "develop" ]] \
  && git merge-base --is-ancestor develop origin/develop; then
  git branch -f develop origin/develop
  aviso "rama develop local actualizada con origin/develop"
else
  aviso "aviso: develop local no se pudo actualizar automáticamente"
fi

url="https://porlaanarquia.antarquia.cl/"
printf '\n\033[32m✓ Cosecha publicada\033[0m  %s\n' "$url"
