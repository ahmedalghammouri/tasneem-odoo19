# نشر نسخة تسنيم التجريبية على سيرفر هوستنجر

Odoo 19 Enterprise + PostgreSQL 16 في Docker، خلف Traefik الموجود على السيرفر. بيانات تجريبية فقط:
لا يوجد ربط حقيقي مع ZATCA ولا مع Chery DMS.

## 1. الدومين
سجل DNS من نوع **A**، الاسم `tasneem`، والقيمة عنوان IP السيرفر. للتأكد: `dig +short tasneem.DOMAIN`

## 2. إنزال المشروع (على السيرفر)
```bash
mkdir -p /opt && cd /opt
git clone https://github.com/ahmedalghammouri/tasneem-odoo19.git
cd tasneem-odoo19
```
المستودع خاص: اسم المستخدم هو حساب جيت هاب، وكلمة المرور هي Fine-grained token لهذا المستودع بصلاحية
Contents: Read-only.

## 3. ملفات Odoo Enterprise (من اللابتوب)
مرخصة، فلا تُرفع على جيت هاب. من PowerShell على اللابتوب:
```powershell
scp D:\tasneem-enterprise-20251208.tgz root@VPS_IP:/opt/
```
ثم على السيرفر:
```bash
mkdir -p /opt/tasneem-odoo19/enterprise
tar -xzf /opt/tasneem-enterprise-20251208.tgz -C /opt/tasneem-odoo19/enterprise
ls /opt/tasneem-odoo19/enterprise/web_enterprise/__manifest__.py
```

## 4. الإعدادات
```bash
cd /opt/tasneem-odoo19
cp .env.hostinger.example .env.hostinger
sed -i "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(openssl rand -hex 24)/" .env.hostinger
sed -i "s/^ADMIN_PASSWORD=.*/ADMIN_PASSWORD=$(openssl rand -hex 8)/" .env.hostinger
nano .env.hostinger      # اكتب APP_DOMAIN واحفظ ADMIN_PASSWORD عندك
chmod 600 .env.hostinger
```

## 5. قاعدة بيانات جديدة ببيانات ديمو جديدة ثم التشغيل
```bash
docker compose -f docker-compose.hostinger.yml --env-file .env.hostinger run --rm init && \
docker compose -f docker-compose.hostinger.yml --env-file .env.hostinger up -d
```
يأخذ حوالي 5 دقائق، ولا يشتغل Odoo إلا بعد نجاح إنشاء القاعدة (`Done. Database tasneem_trial is ready`).
الدخول: `https://APP_DOMAIN`، المستخدم `admin`، وكلمة المرور هي `ADMIN_PASSWORD`.

## المتابعة
```bash
docker compose -f docker-compose.hostinger.yml --env-file .env.hostinger ps
docker compose -f docker-compose.hostinger.yml --env-file .env.hostinger logs -f --tail=100 odoo
```

## قاعدة ثانية بدون بيانات (بجانب الديمو)
نفس الموديولات والتهيئة (الفروع والمخازن ودليل الحسابات والضرائب وقوائم الفحص والتسليم وثلاثة موديلات
سيارات كنموذج)، بدون سيارات أو عملاء أو فواتير أو أي معاملات. تعمل على سب دومين مستقل، ولا تلمس الديمو.

1. سجل DNS من نوع **A** باسم `tasneem-clean` على نفس IP السيرفر.
2. في `.env.hostinger`: `CLEAN_DOMAIN=tasneem-clean.DOMAIN` و `COMPOSE_PROFILES=clean`
3. الإنشاء (حوالي 5 دقائق) ثم التشغيل:
```bash
docker compose -f docker-compose.hostinger.yml --env-file .env.hostinger run --rm init bash /opt/tasneem/init-db.sh clean && \
docker compose -f docker-compose.hostinger.yml --env-file .env.hostinger up -d
```
الدخول: المستخدم `admin` وكلمة المرور `ADMIN_PASSWORD` الموجودة في الملف وقت الإنشاء.

الإعدادات التي غُيّرت يدويا داخل الديمو لا تنتقل إليها. وترحيل فواتير العملاء يحتاج تفعيل ZATCA أولا.

## تحديث الكود بعد تعديل جديد
```bash
cd /opt/tasneem-odoo19 && git pull
docker compose -f docker-compose.hostinger.yml --env-file .env.hostinger stop
docker compose -f docker-compose.hostinger.yml --env-file .env.hostinger run --rm init odoo -d tasneem_trial -u industry360_automotive --workers=0 --no-http --stop-after-init
# لو القاعدة الثانية مستخدمة:
docker compose -f docker-compose.hostinger.yml --env-file .env.hostinger run --rm init odoo -d tasneem_clean -u industry360_automotive --workers=0 --no-http --stop-after-init
docker compose -f docker-compose.hostinger.yml --env-file .env.hostinger up -d
```

## قاعدة فاضية (Empty database)
لو `init` قال إن القاعدة موجودة ومفيهاش بيانات تسنيم، امسحها ثم كرر الخطوة 5:
```bash
docker stop tasneem-trial-odoo
docker exec tasneem-trial-db dropdb -U odoo --force tasneem_trial
```

## البدء من الصفر (Start again from zero)
**يمسح كل قواعد تسنيم (الديمو والقاعدة الثانية) وملفاتها على السيرفر نهائيا**، ولا يلمس المشاريع الأخرى:
```bash
docker compose -f docker-compose.hostinger.yml --env-file .env.hostinger down -v
```
ثم كرر الخطوة 5.
