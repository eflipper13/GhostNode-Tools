# agents.md - Gitea Agent Access

## Token do wykorzystania
- **Token:** `1e7ddff2767461cd0b1071e486cb890449683def`
- Wygenerowany dla konta `nemotron-bot` (typ Bot, bez uprawnień administratora).

## Jak uzyskać do niego dostęp
1. Zaloguj się jako `nemotron-bot` lub użyj tokenu w zmiennej środowiskowej:
   ```bash
   export GITEA_TOKEN=1e7ddff2767461cd0b1071e486cb890449683def
   ```
2. Klonowanie repozytorium po HTTPS z tokenem:
   ```bash
   git clone http://nemotron-bot:$GITEA_TOKEN@192.168.1.28:3000/eflipper13/ghostnode-tools.git
   ```
3. Dostęp do API:
   ```bash
   curl -H "Authorization: token $GITEA_TOKEN" http://192.168.1.28:3000/api/v1/version
   ```

## Uprawnienia konta
- **Typ:** Bot (brak uprawnień administratora).
- **Zakresy:** `write:repository, read:repository, write:issue, read:issue` (pełny workflow issue/PR).
- **Dostęp do repo:** Dodane jako Collaborator z rolą **Write** do repo `eflipper13/ghostnode-tools`.
- **Branch protection:** Włączone na gałęzi `main` – wymagany PR + recenzja, bezpośredni push zablokowany.

## Workflow: Issue → PR → Merge PR → Close Issue + weryfikacja

### 1. Otwórz issue (z poziomu agenta lub API)
```bash
# Przykład przez API (token ma zapisywać issue):
curl -s -X POST \
  -H "Authorization: token $GITEA_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"title": "Test issue from nemotron-bot", "body": "To jest testowy issue utworzony przez bota Nemotron w celu weryfikacji workflow."}' \
  "http://192.168.1.28:3000/api/v1/repos/eflipper13/ghostnode-tools/issues"
```
→ Tworzy issue o numerze np. `#2`, stan `open`.

### 2. Stwórz gałąź roboczą i wprowadź zmiany
```bash
cd ghostnode-tools
git checkout -b feature/short-description-po-angielsku
echo "zmiana" > nowy-plik.txt
git add nowy-plik.txt
git commit -m "Add: new feature description"
git push -u origin feature/short-description-po-angielsku
```

### 3. Utwórz Pull Request (z poziomu agenta/API)
```bash
PR_DATA='{"title": "Feature: short description in English", "body": "Opisz co i dlaczego", "head": "feature/short-description-po-angielsku", "base": "main"}'
curl -s -X POST \
  -H "Authorization: token $GITEA_TOKEN" \
  -H "Content-Type: application/json" \
  -d "$PR_DATA" \
  "http://192.168.1.28:3000/api/v1/repos/eflipper13/ghostnode-tools/pulls"
```
→ Tworzy PR o statusie `open`, `mergeable: true`.

### 4. Zatwórz pull request (merge)
```bash
# Opcja A: przez API
curl -s -X POST \
  -H "Authorization: token $GITEA_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"pull_request_number": 1}' \
  "http://192.168.1.28:3000/api/v1/repos/eflipper13/ghostnode-tools/pulls/1/merge"

# Opcja B: lokalnie (jeśli masz prawa push)
git checkout feature/short-description-po-angielsku
git merge --allow-unrelated-histories main -m "Merge feature: ..."
git push origin main
```

### 5. Zamknij issue po merge'u
Po scaleniu PRa, issue powiązane z PR (np. closes #2 w treści commita) zostanie automatycznie zamknięte. Można to ręcznie potwierdzić:
```bash
curl -s -H "Authorization: token $GITEA_TOKEN" \
     "http://192.168.1.28:3000/api/v1/repos/eflipper13/ghostnode-tools/issues/2" \
     -X PATCH -d '{"state": "closed"}'
```

## Weryfikacja
- Po merge PRa i zamknięciu issue, stan repo powinien odzwierciedlać:
  - Gałąź `main` zawiera nowe pliki/zmiany.
  - Issue jest zamknięte.
- Można to sprawdzić przez API:
  ```bash
  curl -H "Authorization: token $GITEA_TOKEN" http://192.168.1.28:3000/api/v1/repos/eflipper13/ghostnode-tools/pulls
  curl -H "Authorization: token $GITEA_TOKEN" http://192.168.1.28:3000/api/v1/repos/eflipper13/ghostnode-tools/issues?state=closed
  ```

---

**Uwaga:** Wszystkie komunikaty, nazwy gałęzi, treści issue i PR powinny być po angielsku – jest to standardowy wymóg dla czytelności międzynarodowej i automatyzacji.