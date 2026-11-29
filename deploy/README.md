# deploy — онлайн версията на MOVA

Седмица 4 от [`docs/PLAN.md`](../docs/PLAN.md): сайтът, API-то и базата на един Linux сървър, с HTTPS, тестови акаунти за всяка роля и резервни копия.

| Файл | Какво прави |
|---|---|
| `compose.prod.yaml` | Добавя се върху `compose.yaml`. Изисква парола за базата, пуска бисквитките само по HTTPS, добавя `web` (Caddy) и `backup` |
| `web.Dockerfile` | Сглобява сайта (`npm run build`) и го слага в Caddy |
| `Caddyfile` | HTTPS сертификат от Let's Encrypt, `/api` и `/internal` към API-то, всичко друго е сайтът |
| `backup.sh` | Всяка нощ в 03:00 UTC пази базата (`pg_dump`) и файловете на задачите, последните 14 дни |
| `test-accounts.sh` | Тестов акаунт за всяка роля (планировчик, администратор) с нова случайна парола |
| `.env.example` | Образец за `deploy/.env`: адрес и парола за базата. Самият `.env` никога не се качва в Git |

Всичко това е пробвано на лаптоп с `MOVA_DOMAIN=localhost`:
- сайтът отговаря през HTTPS, а `http://` пренасочва към `https://`;
- бисквитката за входа е `Secure` и `HttpOnly`;
- пускане на C4 с работник: готово за 9 сек;
- споделеният линк се отваря без вход;
- резервното копие се възстановява в празна база.

## 1. Сървър (решение D5)

- **Какъв:** Linux (Ubuntu 24.04), 2 процесора, 4 GB памет, около 20 GB диск. Отворени портове 22 (SSH), 80 и 443.
- **Откъде:** решаваме заедно (D5 в плана). Първо проверете безплатните кредити в [GitHub Student Developer Pack](https://education.github.com/pack). Не купувайте нищо, преди да сте се разбрали.
- **Адрес:**
  - Ако има домейн, насочете го към IP-то на сървъра (A запис).
  - Ако няма, използвайте `<IP>.sslip.io`, например `203.0.113.7.sslip.io`. Този адрес сочи към IP-то и Let's Encrypt му дава сертификат.

### Ако е Oracle Cloud (решение 0004)

Oracle има **две** защитни стени. Портовете трябва да се отворят и в двете, иначе сайтът не се отваря отвън, макар че на сървъра всичко работи.

1. **В конзолата на Oracle:**
   - отворете Networking → Virtual Cloud Networks → вашата мрежа → Security Lists → Default;
   - добавете Ingress правила за TCP **80** и **443** от `0.0.0.0/0`;
   - порт 22 обикновено е отворен по подразбиране.
2. **На самия сървър:** образите на Ubuntu при Oracle имат свои правила в `iptables`, които спират всичко освен SSH.

   ```bash
   sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
   sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
   sudo netfilter-persistent save     # правилата да останат и след рестарт
   ```

Проверка от вашия компютър, след като Caddy е пуснат (стъпка 2): `curl -I http://<IP>` трябва да върне `308` към `https://`. Ако `curl` чака и спира по време, някоя от двете стени още е затворена.

Машината е ARM (Ampere A1). Образите, които използваме (`python`, `postgres`, `node`, `caddy`), имат ARM версии, а SUMO 1.28 има ARM пакет. Първото `up --build` е истинската проверка.

### Достъп до кода

Хранилището в GitHub е **частно**, затова `git clone` на сървъра иска достъп. Най-безопасно е с **deploy key**, само за четене и само за този проект:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/mova_deploy -N ""       # на сървъра
cat ~/.ssh/mova_deploy.pub
```

Публичния ключ (`.pub`) го добавя Валери в GitHub: Settings → Deploy keys → Add deploy key. Не отмятайте „Allow write access“. После на сървъра:

```bash
GIT_SSH_COMMAND="ssh -i ~/.ssh/mova_deploy" git clone git@github.com:VATenev23/MOVA.git mova
```

Ако решите проектът да стане публичен (журито и бездруго трябва да види кода), това не е нужно и `git clone https://github.com/VATenev23/MOVA.git mova` работи направо.

## 2. Първо пускане

На сървъра:

```bash
# Docker: https://docs.docker.com/engine/install/ubuntu/
git clone https://github.com/VATenev23/MOVA.git mova && cd mova
cp deploy/.env.example deploy/.env
nano deploy/.env        # MOVA_DOMAIN и POSTGRES_PASSWORD (openssl rand -base64 24)
docker compose -f compose.yaml -f deploy/compose.prod.yaml --env-file deploy/.env up -d --build
```

За по-кратко може да създадете псевдоним:

```bash
alias mova='docker compose -f compose.yaml -f deploy/compose.prod.yaml --env-file deploy/.env'
```

Проверка: `curl https://<адрес>/api/health` трябва да върне `{"status":"ok","database":"ok"}`.

## 3. Районът и акаунтите

Мрежата на Меден рудник (`data/regions/meden-rudnik/generated/`) не е в Git. Има два начина да я сложите на сървъра:
- **копирайте я** от компютъра, на който е направена: `scp -r data/regions/meden-rudnik/generated <сървър>:mova/data/regions/meden-rudnik/`;
- **или я направете наново** с `python -m simulation.region`. За това на сървъра трябва SUMO.

След това:

```bash
mova exec api python -m mova_api.regions add /data/regions/meden-rudnik
sh deploy/test-accounts.sh     # показва паролите само веднъж
```

Паролите дайте директно на журито или на проверяващите. Никога не ги пишете в Git или в чат. Ако пуснете скрипта пак, той сменя паролите.

## 4. Работници

Задачите ги изчисляват работници ([`apps/worker`](../apps/worker/README.md)). `/internal/*` също минава през HTTPS, така че работникът може да е и на друг компютър. За всеки работник:

```bash
mova exec api python -m mova_api.workers add valeri-laptop    # ключът се показва само веднъж
```

На машината на работника:

```powershell
$env:MOVA_WORKER_TOKEN = "..."
python -m mova_worker --api https://<адрес>
```

На сървъра може да има и работник. Тогава му трябва SUMO, а адресът му е `http://api:8000` в мрежата на Docker.

## 5. Резервни копия

`backup` прави копие при пускане и после всяка нощ. Пази последните `BACKUP_KEEP_DAYS` дни в тома `backups`. Всяко копие се проверява с `pg_restore --list`, преди да се приеме.

```bash
mova logs backup                                    # "backup ok: /backups/2026-11-16T0300Z (...)"
mova exec backup ls /backups
mkdir -p mova-backups && docker cp "$(mova ps -q backup)":/backups/. ./mova-backups/    # копие извън сървъра
```

Копие в същия сървър не пази от загубен сървър. Поне веднъж седмично свалете `mova-backups` на друго място.

**Възстановяване** (изтрива сегашните данни, затова първо направете ново копие):

```bash
mova stop api
mova exec backup sh -c 'dropdb -h db -U mova mova && createdb -h db -U mova mova && pg_restore -h db -U mova -d mova /backups/<ден>/mova.dump'
mova run --rm -T --no-deps api tar -xzf - -C /app/storage < mova-backups/<ден>/storage.tar.gz   # файловете са по SHA-256, презаписването е безопасно
mova start api
```

## 6. Нова версия

```bash
git pull
mova up -d --build      # миграциите на базата се пускат сами при старта на API-то
```

## 7. Проверка от друг компютър и мрежа (изход 4)

От компютър, който не е на отбора, и през друга мрежа (например мобилни данни):
- [ ] `https://<адрес>` се отваря без предупреждение за сертификата;
- [ ] вход с тестовия планировчик → „Пусни“ → A, B и C стават „готово“ → сравнението се показва;
- [ ] споделеният линк се отваря в частен прозорец без вход;
- [ ] администраторът вижда пусканията на планировчика, а планировчикът не вижда чужди;
- [ ] на телефон страницата се събира без хоризонтално превъртане.

На Windows в Git Bash пишете `MSYS_NO_PATHCONV=1` пред командите с `/data/...`, иначе Git Bash променя пътя. На сървъра това не трябва.
