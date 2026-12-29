#!/usr/bin/env bash
# The public site answers, protects itself, and « Créer mon école » leads to the form. Usage: public_site_check.sh http://127.0.0.1:8088
set -euo pipefail
B="$1"; T="$(mktemp -d)"; fail() { echo "::error::$1"; exit 1; }
get() { curl -s -o "$T/body" -D "$T/head" -w '%{http_code}' "$B$1"; }
[ "$(get /)" = 200 ] || fail "accueil"
for h in content-security-policy strict-transport-security x-content-type-options referrer-policy; do grep -qi "^$h:" "$T/head" || fail "en-tête $h absent"; done
# The only script written in the page is the one the policy names.
sum="$(python3 -c 'import re,sys,hashlib,base64; print("\n".join(base64.b64encode(hashlib.sha256(s.encode()).digest()).decode() for s in re.findall(r"<script>(.*?)</script>", open(sys.argv[1],encoding="utf-8").read(), re.S)))' "$T/body")"
[ "$(echo "$sum" | wc -l)" = 1 ] && grep -qF "sha256-$sum" "$T/head" || fail "le script de la page n'est pas celui que la règle autorise"
for f in $(grep -oE '(src|href)="(img|font|site)[^"]*"' "$T/body" | cut -d'"' -f2 | sort -u) img/partage.jpg; do [ "$(get "/$f")" = 200 ] || fail "fichier manquant : $f"; done
[ "$(get '/creer-mon-ecole?formule=FR')" = 302 ] || fail "« Créer mon école » ne mène nulle part"
grep -qiE '^location: https://(staging|app)\.myeducsync\.com/creer-mon-ecole\?formule=FR' "$T/head" || fail "« Créer mon école » perd l'adresse ou la formule"
[ "$(get /nulle-part)" = 404 ] && grep -q "n’existe pas" "$T/body" || fail "page introuvable"
[ "$(get /Dockerfile)" = 404 ] && [ "$(get /nginx.conf)" = 404 ] || fail "un fichier technique est lisible"
echo "Site public : tout est bon."
