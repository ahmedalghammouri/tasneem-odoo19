# دليل أعمدة ملفات الترحيل / Migration CSV column guide

الملفات بترميز UTF-8 وفاصلة (,) بين الأعمدة. الصف الأول عناوين الأعمدة كما هي. الصف الثاني في كل قالب **مثال تجريبي فقط** ويُحذف قبل التحميل.
Files are UTF-8, comma-separated. Keep the header row exactly as is. The second row of each template is a **synthetic example only**; delete it before loading.

> لا تُحمَّل بيانات العميل الحقيقية في بيئة التطوير أو الاختبار. / Never load real client data into development or test databases.
> القيم النظامية (الرقم الضريبي، السجل التجاري، الآيبان) تُدخل في الإنتاج فقط بعد اعتماد العميل. / Legal values (VAT, CR, IBAN) are entered in production only, after client approval.

## التحميل / Loading

من: إدارة السيارات > الإعدادات > استيراد البيانات الافتتاحية (مدير النظام فقط). اختر نوع البيانات وارفع الملف ثم **فحص**: يجرب كل صف ولا يحفظ شيئًا، ويعرض خطأ كل صف. بعد التصحيح **استيراد**. الترتيب: الموردون، العملاء، الموظفون، المركبات، ثم الأرصدة الافتتاحية.
From Vehicle Management > Configuration > Import Opening Data (administrator only). Choose the data, upload the file, then **Check**: every row is tried, nothing is kept, and each error is listed. Correct, then **Import**. Order: vendors, customers, employees, vehicles, opening balances.

## customers.csv — العملاء / Customers

| العمود / Column | الوصف بالعربية | Description | إلزامي / Required |
|---|---|---|---|
| name | الاسم كما يظهر في المستندات | Name as printed on documents | ✔ |
| name_ar | الاسم بالعربية | Arabic name | |
| is_company | 1 = شركة، 0 = فرد | 1 = company, 0 = individual | ✔ |
| phone / email | الهاتف والبريد | Phone and e-mail | |
| street / city | العنوان والمدينة | Street and city | |
| country_code | رمز الدولة (SA) | ISO country code (SA) | ✔ |
| vat | الرقم الضريبي للشركات | VAT number (companies) | |
| company_registry | السجل التجاري | Commercial registration | |
| national_id | الهوية أو الإقامة للأفراد | National ID or Iqama (individuals) | |
| branch | الفرع (KHB أو AHS) | Branch (KHB or AHS) | |
| lang | لغة المستندات (ar_001 أو en_US) | Document language (ar_001 or en_US) | ✔ |

## vendors_banks.csv — الموردون والبنوك / Vendors and banks

| العمود / Column | الوصف بالعربية | Description | إلزامي / Required |
|---|---|---|---|
| name, name_ar | الاسم بالإنجليزية والعربية | Name (English, Arabic) | ✔ |
| partner_type | vendor = مورد، finance_bank = بنك تمويل | vendor or finance_bank | ✔ |
| phone, email, city, country_code | بيانات الاتصال | Contact data | |
| vat, company_registry | الرقم الضريبي والسجل التجاري | VAT and CR | |
| bank_name, iban | بنك المورد ورقم الآيبان (للإنتاج فقط) | Vendor bank and IBAN (production only) | |

## vehicle_models_variants.csv — الطرازات والفئات / Vehicle models and variants

| العمود / Column | الوصف بالعربية | Description | إلزامي / Required |
|---|---|---|---|
| brand | العلامة التجارية | Brand | ✔ |
| model | اسم الطراز (يصبح اسم المنتج) | Model name (product name) | ✔ |
| model_year | سنة الصنع | Model year | ✔ |
| trim | الفئة | Trim | ✔ |
| colour | اللون | Colour | ✔ |
| list_price | سعر البيع قبل الضريبة | Sales price before VAT | |
| purchase_price | سعر الشراء المتوقع | Expected purchase price | |

كل صف يمثل فئة (طراز + سنة + فئة + لون). / One row per variant (model + year + trim + colour).

## opening_vins.csv — أرصدة المركبات الافتتاحية / Opening VIN stock

يُحمَّل من: المخزون > Vehicles > Import Opening VINs (مدير المركبات فقط). يتم أولاً **فحص تجريبي** يعرض الأخطاء ولا يُنشئ شيئاً.
Loaded from Inventory > Vehicles > Import Opening VINs (Vehicle Manager only). A **dry run** first lists errors and creates nothing.

| العمود / Column | الوصف بالعربية | Description | إلزامي / Required |
|---|---|---|---|
| vin | رقم الهيكل، 17 خانة بدون I و O و Q (تُحذف المسافات والشرطات) | VIN, 17 characters, no I/O/Q (spaces and hyphens removed) | ✔ |
| model | اسم الطراز كما في Odoo | Model name as in Odoo | ✔ |
| model_year, trim, colour | قيم الفئة كما في Odoo (كل خصائص الفئة) | Variant values as in Odoo (all of the variant's attributes) | ✔ |
| branch | رمز المستودع (KHB، AHS) أو اسم الفرع | Warehouse code (KHB, AHS) or branch name | ✔ |
| location | الموقع داخل المستودع (Yard، Showroom ...)؛ فارغ = المخزن الرئيسي | Location in the warehouse; empty = main stock | |
| unit_cost | تكلفة الشراء للوحدة (أكبر من صفر) | Unit purchase cost (> 0) | ✔ |
| landed_cost | التكاليف الإضافية (شحن، تخليص) | Landed cost (freight, clearance) | |
| commercial_state | available أو on_hold | available or on_hold | |
| received_date | تاريخ الاستلام الأصلي YYYY-MM-DD (لأعمار المخزون) | Original receipt date YYYY-MM-DD (for aging) | |

التكلفة الافتتاحية = unit_cost + landed_cost، وتُسجل عبر تسوية المخزون القياسية.
Opening cost = unit_cost + landed_cost, posted through the standard inventory adjustment.

## employees.csv — الموظفون / Employees (بيانات الهوية والوظيفة فقط / identity and job fields only)

| العمود / Column | الوصف بالعربية | Description | إلزامي / Required |
|---|---|---|---|
| name, name_ar | الاسم | Name | ✔ |
| identification_id | رقم الهوية / الإقامة | National ID / Iqama number | |
| job_title | المسمى الوظيفي | Job title | ✔ |
| department | القسم (Sales، Warehouse، Finance، HR، Management، Service) | Department | ✔ |
| branch | الفرع (KHB أو AHS) | Branch | ✔ |
| work_email, work_phone | بيانات العمل | Work contact | |
| manager | اسم المدير المباشر، ويُكتب صفه قبل موظفيه | Direct manager's name; the manager's row comes first | |
| contract_start | تاريخ بداية العقد YYYY-MM-DD | Contract start date YYYY-MM-DD | |

**لا تُضاف الرواتب أو بيانات الرواتب في هذا الملف.** / **No salary or payroll values in this file.**

## opening_balances.csv — الأرصدة الافتتاحية / Opening balances

| العمود / Column | الوصف بالعربية | Description | إلزامي / Required |
|---|---|---|---|
| branch | الفرع (KHB أو AHS) | Branch (KHB or AHS) | ✔ |
| account | رقم الحساب | Account code | ✔ |
| partner | العميل أو المورد كما استُورد، لحسابات الذمم | Customer or vendor as imported, for receivables and payables |  |
| debit | مدين | Debit | المدين أو الدائن |
| credit | دائن | Credit | المدين أو الدائن |
| due_date | تاريخ الاستحقاق | Due date |  |
| reference | المرجع | Reference |  |

لا تكتب مخزون المركبات في هذا الملف، فهو يأتي من ملف أرصدة المركبات. يجب أن يتساوى المدين والدائن لكل فرع. الناتج قيد **مسودة** لكل فرع يراجعه المحاسب ثم يعتمده شخص ثانٍ.
The vehicle stock is not in this file: it comes from opening_vins.csv. Debit equals credit for each branch. The result is one **draft** entry per branch, checked by the accountant and approved by a second person.
