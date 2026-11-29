# سيناريوهات اختبار القبول (UAT) / User Acceptance Test scripts

قاعدة البيانات: `tasneem_dev` على http://localhost:8069 (بيانات تجريبية فقط).
مسارات القوائم وأسماء الأزرار مأخوذة من tasneem_dev بالواجهة العربية.
**فواتير العملاء في tasneem_dev:** الربط مع ZATCA غير مُفعّل، فيرفض النظام ترحيل الفواتير في دفتري فواتير عملاء الخبر (KHB) والأحساء (AHS). قبل ترحيل أي فاتورة عميل اختر في حقل الدفتر: DEMO Sales - not sent to ZATCA (synthetic). في staging والإنتاج تُستخدم دفاتر الفروع بعد الربط مع ZATCA.

Database: `tasneem_dev` at http://localhost:8069 (synthetic data only).
Menu paths were read from tasneem_dev (English interface; the Arabic section uses the Arabic interface labels).
**Customer invoices on tasneem_dev:** ZATCA is not onboarded, so posting is refused in the branch customer invoice journals (KHB, AHS). Before posting any customer invoice, set its Journal to DEMO Sales - not sent to ZATCA (synthetic). In staging and production the branch journal is used after ZATCA onboarding.

---

## القسم العربي

| # | السيناريو | الخطوات | النتيجة المتوقعة | ناجح / راسب | الاختبار الآلي |
|---|---|---|---|---|---|
| 1 | الشراء والاستلام | 1) الشراء > الطلبات > أوامر الشراء > جديد، مورد، منتج مركبة، الكمية 2. 2) تأكيد (فوق الحد يحتاج اعتماد المدير). 3) المخزون > العمليات > التحويلات > الإيصالات، إدخال رقمي هيكل. 4) تصديق. | تُنشأ مركبتان بحالة متاحة، وكل رقم هيكل في حركة مستقلة بتكلفته. | ☐ | TC-VIN-01، TC-PUR-01، TC-CST-01 |
| 2 | التكاليف الإضافية | 1) المخزون > العمليات > التعديلات > إجمالي التكاليف > جديد. 2) اختيار الإيصال، وفي أرقام الهيكل هذه فقط اختيار رقم هيكل واحد. 3) إضافة بند شحن، احتساب، تصديق. | ترتفع تكلفة رقم الهيكل المختار فقط. | ☐ | TC-CST-01، TC-CST-03 |
| 3 | الحجز وانتهاؤه | 1) المبيعات > الطلبات > عروض الأسعار > جديد، بند مركبة. 2) زر حجز رقم الهيكل في البند واختيار رقم هيكل. 3) تغيير تاريخ الانتهاء إلى الماضي وتشغيل مهمة "المركبات: إنهاء الحجوزات المنتهية". | الحجز نشط والمركبة محجوزة؛ بعد الانتهاء يصبح الحجز منتهي والمركبة متاحة. | ☐ | TC-SAL-01، TC-RES-03 |
| 4 | بيع نقدي | 1) عرض سعر مع حجز. 2) تسجيل عربون. 3) تأكيد. 4) إنشاء الفاتورة، واختيار دفتر DEMO (في tasneem_dev)، وترحيلها ثم سداد الباقي. 5) فحص PDI ثم جاهزة للتسليم ثم التسليم. | العربون يُخصم من الفاتورة؛ المركبة مسلّمة. | ☐ | TC-FIN-05، TC-HND-01، TC-HND-03 |
| 5 | بيع ممول مع أمر شراء البنك | 1) عرض سعر وحجز. 2) زر التمويل: جهة التمويل، رقم الطلب، Bank PO. 3) إرسال ثم اعتماد ثم إرفاق خطاب الموافقة ثم صرف. 4) تأكيد وفوترة (اختيار دفتر DEMO قبل الترحيل في tasneem_dev). | رقم Bank PO يظهر على الطلب والفاتورة؛ تكرار الرقم في نفس الشركة مرفوض. | ☐ | TC-FNC-01، TC-BPO-01، TC-BPO-02 |
| 6 | الإلغاء وقرار العربون | 1) طلب عليه حجز وعربون. 2) تبويب بيع المركبة: سبب الإلغاء، قرار العربون (استرداد/احتفاظ). 3) اعتماد القرار من مدير المركبات. 4) إلغاء. | لا يُلغى بدون سبب وقرار معتمد؛ المركبة تعود متاحة ولا تُنشأ دفعة. | ☐ | TC-RES-05b، TC-RET-01 |
| 7 | الفحص قبل التسليم والتسليم | 1) المخزون > المركبات > الفحص قبل التسليم (PDI) > جديد، بدء، تعبئة النتائج، نجاح. 2) من بطاقة المركبة: جاهزة للتسليم. 3) المخزون > المركبات > محاضر التسليم > جديد: مسح رقم الهيكل، المستلم، التوقيعات، تصديق التسليم. | لا يمر الفحص مع مشكلة مفتوحة؛ رقم هيكل خاطئ مرفوض؛ التسليم يصدّق أمر التسليم. | ☐ | TC-PDI-01، TC-HND-01، TC-HND-03 |
| 8 | المرتجع | 1) أمر التسليم المنفذ > إرجاع. 2) تصديق المرتجع. 3) إشعار دائن من الفاتورة (عكس). | المركبة موقوفة ولا تُحجز حتى يجتاز فحص جديد ويفرج عنها المدير. | ☐ | TC-RET-02، TC-RET-03، TC-RET-04، TC-CST-04 |
| 9 | التحويل بين الفروع ثم البيع | 1) المخزون > المركبات > المركبات، فتح مركبة في الخبر، زر تحويل إلى فرع واختيار الأحساء (بيع داخلي بالتكلفة). 2) استلام الأحساء: المخزون > العمليات > التحويلات > الإيصالات. 3) البيع من الأحساء. | أثناء النقل الحالة واردة ولا تُباع؛ تكلفة البيع في الأحساء = التكلفة الأصلية؛ لا هامش للخبر. | ☐ | TC-INV-03، TC-INV-04، TC-CST-05 |
| 10 | طباعة المستندات | من الطلب/الدفعة/الفحص/التسليم: زر الطباعة واختيار المستند، بعميل لغته العربية ثم الإنجليزية. | المستند بلغة العميل، العربية من اليمين لليسار؛ الفاتورة المبدئية "ليست فاتورة ضريبية". | ☐ | RPT-01 … RPT-10 |
| 11 | منع بيع علامة يملكها DMS | 1) المخزون > المركبات > Chery DMS > العلامات التجارية: تفعيل المبيعات عبر DMS لعلامة. 2) تأكيد طلب بيع لمركبة من هذه العلامة. | التأكيد مرفوض برسالة واضحة؛ الشراء والتحويل يعملان. | ☐ | DMS-03، DMS-04 |
| 12 | استيراد الأرصدة الافتتاحية | المخزون > المركبات > استيراد أرصدة المركبات الافتتاحية: رفع الملف، فحص (تجريبي)، تصحيح الأخطاء، تأكيد الاستيراد. | لا شيء يُنشأ مع وجود أخطاء؛ بعد التأكيد تظهر المركبات بالموقع والتكلفة الصحيحة. | ☐ | MIG-01، MIG-02، MIG-03 |

---

## English section

| # | Flow | Steps | Expected result | Pass / Fail | Automated test |
|---|---|---|---|---|---|
| 1 | Purchase and receipt | 1) Purchase > Orders > Purchase Orders > New: vendor, vehicle product, qty 2. 2) Confirm (above the threshold it needs a manager's approval). 3) Inventory > Operations > Transfers > Receipts: enter two VINs. 4) Validate. | Two vehicles, Available; each VIN in its own move at its own cost. | ☐ | TC-VIN-01, TC-PUR-01, TC-CST-01 |
| 2 | Landed cost | 1) Inventory > Operations > Adjustments > Landed Costs > New. 2) Pick the receipt; in "Only these VINs" pick one VIN. 3) Add a freight line, Compute, Validate. | Only that VIN's cost increases. | ☐ | TC-CST-01, TC-CST-03 |
| 3 | Reservation and expiry | 1) Sales > Orders > Quotations > New with a vehicle line. 2) "Reserve VIN" on the line, pick a VIN. 3) Set the expiry in the past and run the scheduled action "Vehicles: expire reservations". | Reservation Active and vehicle Reserved; after expiry the reservation is Expired and the vehicle Available. | ☐ | TC-SAL-01, TC-RES-03 |
| 4 | Cash sale | 1) Quotation with reservation. 2) Register Deposit. 3) Confirm. 4) Create the invoice, set the DEMO journal (on tasneem_dev), post it, pay the balance. 5) PDI, Ready for Handover, handover. | The deposit is applied to the invoice; the vehicle is Delivered. | ☐ | TC-FIN-05, TC-HND-01, TC-HND-03 |
| 5 | Financed sale with Bank PO | 1) Quotation and reservation. 2) Financing button: provider, application number, Bank PO. 3) Submit, Approve, attach the approval letter, Release. 4) Confirm and invoice (set the DEMO journal before posting on tasneem_dev). | Bank PO shows on the order and the invoice; the same number twice in one company is refused. | ☐ | TC-FNC-01, TC-BPO-01, TC-BPO-02 |
| 6 | Cancellation and deposit decision | 1) Order with reservation and deposit. 2) Vehicle Sale tab: cancellation reason, deposit decision (Refund/Retain). 3) Vehicle Manager approves the decision. 4) Cancel. | Refused without reason and approved decision; the vehicle returns to Available; no payment is created. | ☐ | TC-RES-05b, TC-RET-01 |
| 7 | PDI and handover | 1) Inventory > Vehicles > Inspections (PDI) > New, Start, fill results, Pass. 2) On the vehicle: Ready for Handover. 3) Inventory > Vehicles > Handovers > New: scan the VIN, recipient, signatures, Validate Handover. | An open issue blocks passing; a wrong VIN is refused; the handover validates the delivery. | ☐ | TC-PDI-01, TC-HND-01, TC-HND-03 |
| 8 | Return | 1) Done delivery > Return. 2) Validate the return. 3) Credit note from the invoice (Reverse). | The vehicle is On Hold and cannot be reserved until a new PDI passes and a manager releases it. | ☐ | TC-RET-02, TC-RET-03, TC-RET-04, TC-CST-04 |
| 9 | Inter-branch transfer and sale | 1) Inventory > Vehicles > Vehicles, open a vehicle at Al Khobar, "Transfer to Branch", choose Al Ahsa (an internal sale at cost). 2) Al Ahsa receipt: Inventory > Operations > Transfers > Receipts. 3) Sell from Al Ahsa. | In transit the vehicle is Incoming and cannot be sold; Al Ahsa's cost of sale equals the original cost; no margin at Al Khobar. | ☐ | TC-INV-03, TC-INV-04, TC-CST-05 |
| 10 | Document printing | From the order/payment/PDI/handover: Print, choose the document; customer in Arabic, then in English. | Printed in the customer's language, Arabic right-to-left; the pro forma says "This is not a tax invoice". | ☐ | RPT-01 … RPT-10 |
| 11 | DMS-owned brand block | 1) Inventory > Vehicles > Chery DMS > Vehicle Brands: tick "Sales Owned by DMS". 2) Confirm a sale for that brand. | Confirmation refused with a clear message; purchase and transfer still work. | ☐ | DMS-03, DMS-04 |
| 12 | Opening VIN import | Inventory > Vehicles > Import Opening VINs: upload, Check (dry run), fix errors, Confirm Import. | Nothing is created while errors exist; afterwards vehicles show at the right location and cost. | ☐ | MIG-01, MIG-02, MIG-03 |

