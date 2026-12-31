# سيناريوهات اختبار القبول / User acceptance tests

The 11 areas of the Blueprint acceptance criteria, in its order. Each area is signed by its owner at Tasneem.
Run them on the demo database, signed in with the job role written in the step (`docs/ROLE_MATRIX.md`). Synthetic data only.
Areas 7 to 10 run with the DMS simulator until the connection to Chery is open; they are repeated on the real connection.
E-invoice steps need the ZATCA test environment (one-time password entered by Tasneem).

المجالات الـ 11 لمعايير القبول في الـ Blueprint بنفس ترتيبها، ويوقّع كل مجال مسؤوله في تسنيم. تُنفّذ على قاعدة العرض
بحساب الدور الوظيفي المذكور في الخطوة، وببيانات تجريبية فقط. المجالات من 7 إلى 10 تُنفّذ بمحاكي الـ DMS حتى يُفتح الربط
مع شيري، ثم تُعاد على الربط الفعلي. خطوات الفاتورة الإلكترونية تحتاج بيئة اختبار الهيئة.

---

## القسم العربي

### 1. المشتريات والمخزون (اعتماد: المستودع والمالية)

| # | الدور | الخطوات | النتيجة المتوقعة | ناجح / راسب |
|---|---|---|---|---|
| 1.1 | مسؤول المشتريات | أمر شراء لمركبتين أعلى من 50,000 ريال، ثم تأكيد | ينتظر الأمر اعتماد المدير العام | ☐ |
| 1.2 | أمين المستودع | استلام الأمر وإدخال رقمي هيكل ثم تصديق | مركبتان موقوفتان حتى ينجح فحص الاستلام | ☐ |
| 1.3 | أمين المستودع | فحص الاستلام: نجاح لمركبة، وعيب مع ملاحظة للأخرى | الأولى متاحة، والثانية موقوفة ويصل إشعار لمدير الفرع | ☐ |
| 1.4 | أمين المستودع | إدخال رقم هيكل مكرر أو من 16 خانة | يُرفض | ☐ |
| 1.5 | محاسب | تكلفة إضافية على رقم هيكل واحد ثم تصديق | ترتفع تكلفة هذا الرقم فقط | ☐ |
| 1.6 | مدير الفرع | تحويل المركبة إلى الفرع الآخر ثم استلامها هناك | قيد النقل لا تُباع، وتصل بنفس التكلفة وبلا ضريبة | ☐ |
| 1.7 | محاسب | مطابقة تقييم أرقام الهيكل مع حساب المخزون في إقفال الشهر | لا فرق، أو فرق مشروح | ☐ |

### 2. من العميل إلى التسليم (اعتماد: المبيعات والتسليم)

| # | الدور | الخطوات | النتيجة المتوقعة | ناجح / راسب |
|---|---|---|---|---|
| 2.1 | مستشار مبيعات | إنشاء عميل بجوال مسجل من قبل | يُرفض ويفتح العميل الموجود | ☐ |
| 2.2 | مستشار مبيعات | عرض سعر برقم هيكل ثم إصداره | المركبة محجوزة ثلاثة أيام | ☐ |
| 2.3 | مستشار مبيعات | عرض ثانٍ لنفس العميل والمركبة | يُرفض | ☐ |
| 2.4 | مستخدمان معًا | حجز نفس رقم الهيكل في اللحظة نفسها | ينجح حجز واحد فقط | ☐ |
| 2.5 | مدير النظام | جعل انتهاء الحجز في الماضي وتشغيل مهمة إنهاء الحجوزات | المركبة متاحة تلقائيًا | ☐ |
| 2.6 | مستشار مبيعات | خصم أعلى من حده | ينتظر اعتماد مدير الفرع، ثم المدير العام فوق حد المدير | ☐ |
| 2.7 | مستشار ثم أمين صندوق | طلب عربون ثم تأكيد استلامه | يُطبع السند ويُخصم من الفاتورة | ☐ |
| 2.8 | مستشار ثم محاسب | تأكيد البيع ثم إصدار الفاتورة وسدادها | الصفقة مقفلة، والتكلفة مسجلة على رقم الهيكل | ☐ |
| 2.9 | أمين المستودع | الفحص قبل التسليم، ثم التسليم برقم هيكل خاطئ، ثم بالصحيح مع التوقيعين | الخاطئ يُرفض، والصحيح يغلق التسليم | ☐ |
| 2.10 | مستشار ثم محاسب | بيع ممول: اعتماد جهة التمويل ورقم أمر شراء البنك ثم الفوترة | لا فوترة بدون الرقم، والفاتورة باسم الجهة المحددة في الاعتماد | ☐ |

### 3. التسعير وتجربة القيادة (اعتماد: المبيعات)

| # | الدور | الخطوات | النتيجة المتوقعة | ناجح / راسب |
|---|---|---|---|---|
| 3.1 | مستشار مبيعات | تطبيق قائمة أسعار ثم كوبون ثم عرض ترويجي على عروض أسعار منفصلة | السعر صحيح في كل حالة | ☐ |
| 3.2 | مستشار مبيعات | عرضان ترويجيان على صفقة واحدة | الثاني يحتاج المدير العام | ☐ |
| 3.3 | مستشار مبيعات | حجز تجربة قيادة، ثم حجز ثانٍ لنفس المركبة والوقت | الثاني يُرفض | ☐ |
| 3.4 | مستشار مبيعات | إنهاء التجربة بدون نتيجة ثم بنتيجة | النتيجة إلزامية وتظهر في التقرير | ☐ |

### 4. إلغاء ومرتجع السيارة (اعتماد: المبيعات والمالية)

| # | الدور | الخطوات | النتيجة المتوقعة | ناجح / راسب |
|---|---|---|---|---|
| 4.1 | مستشار ثم مدير الفرع | إلغاء صفقة عليها عربون: السبب وقرار العربون ثم الاعتماد | تُحرر المركبة، ويُجهّز الاسترداد أو الاحتفاظ كمسودة | ☐ |
| 4.2 | محاسب ثم المدير المالي | طلب اعتماد الاسترداد ثم ترحيله | لا يعتمد من أعد المستند | ☐ |
| 4.3 | مستشار ثم مدير الفرع | طلب إرجاع لمركبة مسلّمة ثم اعتماده واستلامها | لا استلام بدون طلب معتمد، والمركبة موقوفة حتى فحص جديد | ☐ |
| 4.4 | محاسب | إشعار دائن مرتبط بالفاتورة الأصلية | يُغلق طلب الإرجاع بعد الاستلام والإشعار | ☐ |

### 5. الإقفال المالي (اعتماد: المالية)

| # | الدور | الخطوات | النتيجة المتوقعة | ناجح / راسب |
|---|---|---|---|---|
| 5.1 | مدير النظام | استيراد الموردين والعملاء والموظفين والمركبات ثم الأرصدة الافتتاحية: فحص ثم استيراد | الفحص لا يحفظ شيئًا، والأرصدة قيد مسودة متوازن لكل فرع | ☐ |
| 5.2 | محاسب | مطابقة القيد الافتتاحي مع ميزان المراجعة ثم طلب اعتماده | يعتمده شخص ثانٍ | ☐ |
| 5.3 | محاسب | تكلفة تصل بعد بيع المركبة | تنتقل إلى تكلفة المبيعات لنفس رقم الهيكل | ☐ |
| 5.4 | محاسب | مهام إقفال الشهر، مع ترك فرق بلا ملاحظة | لا تُرسل للمراجعة حتى يُصحح الفرق أو يُشرح | ☐ |
| 5.5 | المدير المالي | إغلاق الشهر، ثم ترحيل قيد داخله، ثم إعادة فتحه بسبب | الترحيل يُرفض، والسبب محفوظ في السجل | ☐ |
| 5.6 | محاسب | فاتورة شركة وفاتورة فرد وإشعار دائن في بيئة اختبار الهيئة | تُقبل ويظهر رمز QR | ☐ |

### 6. الرواتب (اعتماد: الموارد البشرية والمالية)

| # | الدور | الخطوات | النتيجة المتوقعة | ناجح / راسب |
|---|---|---|---|---|
| 6.1 | مسؤول الموارد البشرية | احتساب القسائم قبل إغلاق المدخلات | يُرفض | ☐ |
| 6.2 | مسؤول ثم مدير الموارد البشرية | تحميل المدخلات ومعالجة الاستثناءات ثم إغلاقها | لا يغلقها من أعدها | ☐ |
| 6.3 | مسؤول الموارد البشرية | احتساب: راتب عادي، وعمل إضافي، وغياب، وإجازة، وملتحق في منتصف الشهر، وتسوية شهر سابق | كل بند ظاهر في القسيمة ومطابق للحساب اليدوي | ☐ |
| 6.4 | مسؤول ثم مدير الموارد البشرية | إنهاء خدمة: إخلاء الطرف ثم اعتماد التسوية ثم آخر قسيمة | المكافأة ورصيد الإجازة المعتمدان ضمن الصافي | ☐ |
| 6.5 | مدير الموارد البشرية | مراجعة فروق الرواتب ثم اعتماد القسائم | لا يعتمدها من احتسبها | ☐ |
| 6.6 | محاسب | قيد الرواتب وملف حماية الأجور | القيد متوازن، وإجمالي الملف يساوي صافي القسائم | ☐ |
| 6.7 | الموارد البشرية والمالية | تشغيل متوازٍ مع الرواتب الحالية لفترة واحدة | كل فرق مشروح ومعتمد | ☐ |

### 7. العملاء والسيارات IF-01 وIF-05 (اعتماد: المبيعات وفريق DMS)

| # | الخطوات | النتيجة المتوقعة | ناجح / راسب |
|---|---|---|---|
| 7.1 | رسالة عميل جديد من الـ DMS | عميل جديد بالمعرّفين | ☐ |
| 7.2 | رسالة عميل جواله أو هويته موجودة في أودو | يُربط ولا يتكرر | ☐ |
| 7.3 | رسالة مركبة برقم هيكل موجود | تُربط ولا تتكرر | ☐ |
| 7.4 | عميل ومركبة من أودو يظهران في الـ DMS | بعد فتح الربط فقط | ☐ |

### 8. كميات القطع IF-02 (اعتماد: المالية وفريق DMS)

| # | الخطوات | النتيجة المتوقعة | ناجح / راسب |
|---|---|---|---|
| 8.1 | رسائل حركة وإرجاع وتسوية | كميات أودو تساوي الـ DMS | ☐ |
| 8.2 | المطابقة اليومية | لا فرق غير مشروح | ☐ |
| 8.3 | محاولة نقل قطعة أو تعديل كميتها من أودو | تُرفض | ☐ |

### 9. مرجع أمر الصيانة IF-03 (اعتماد: المالية وفريق DMS)

| # | الخطوات | النتيجة المتوقعة | ناجح / راسب |
|---|---|---|---|
| 9.1 | رسالة أمر صيانة ثم تغيير حالته ثم إغلاقه أو إلغاؤه | يظهر للقراءة فقط بعميله ورقم هيكله وحالته الأخيرة | ☐ |
| 9.2 | محاولة إنشاء أمر أو تعديله من أودو | غير متاحة | ☐ |

### 10. فواتير القطع والصيانة IF-04 وIF-06 (اعتماد: المالية وفريق DMS)

| # | الخطوات | النتيجة المتوقعة | ناجح / راسب |
|---|---|---|---|
| 10.1 | فاتورة يدفعها العميل، مرسلة مرتين | تُرحّل مرة واحدة بنفس الإجمالي وبلا حركة مخزون | ☐ |
| 10.2 | أمر ضمان أو داخلي | لا فاتورة عميل | ☐ |
| 10.3 | فاتورة بإجمالي مختلف | تقف في الاستثناءات | ☐ |
| 10.4 | إشعار دائن من الـ DMS | يرتبط بفاتورته الأصلية | ☐ |
| 10.5 | إرسال الفاتورة للهيئة في بيئة الاختبار | تُقبل | ☐ |

### 11. الصلاحيات والجاهزية (اعتماد: الإدارة وتقنية المعلومات)

| # | الخطوات | النتيجة المتوقعة | ناجح / راسب |
|---|---|---|---|
| 11.1 | الدخول بكل دور من الأدوار الـ 11 | كل دور يرى ما في المصفوفة فقط | ☐ |
| 11.2 | مستشار مبيعات يبحث عن التكلفة أو الهامش أو الرواتب أو عملاء زميله | غير متاحة | ☐ |
| 11.3 | مراجع الحسابات يحاول تعديل قيد | يُرفض | ☐ |
| 11.4 | مراجعة مطابقة الترحيل وسجل التدريب والعيوب المفتوحة | لا عيب حرج مفتوح | ☐ |

---

## English section

### 1. Purchase and stock (approved by Warehouse and Finance)

| # | Role | Steps | Expected result | Pass / Fail | Automated test |
|---|---|---|---|---|---|
| 1.1 | Purchasing Officer | Purchase order for two vehicles above 50,000 SAR, confirm | Waits for the General Manager | ☐ | TC-PUR-01 |
| 1.2 | Storekeeper | Receive with two VINs, validate | Two vehicles on hold until the receipt inspection passes | ☐ | TC-VIN-01 |
| 1.3 | Storekeeper | Inspection: pass one, a defect with a note on the other | The first is available; the second is held and the Branch Manager is notified | ☐ | TC-PDI-01 |
| 1.4 | Storekeeper | Enter a VIN that exists, or one of 16 characters | Refused | ☐ | TC-VIN-01 |
| 1.5 | Accountant | Landed cost on one VIN, validate | Only that VIN's cost rises | ☐ | TC-CST-01 |
| 1.6 | Branch Manager | Transfer the vehicle to the other branch and receive it there | Not for sale in transit; arrives at the same cost, no VAT | ☐ | TC-INV-03, TC-INV-04 |
| 1.7 | Accountant | Compare the VIN valuation with the stock account in the month close | No difference, or an explained one | ☐ | FH |

### 2. Lead to delivery (approved by Sales and handover)

| # | Role | Steps | Expected result | Pass / Fail | Automated test |
|---|---|---|---|---|---|
| 2.1 | Sales Advisor | Create a customer with a phone that is registered | Refused; the existing customer opens | ☐ | BC |
| 2.2 | Sales Advisor | Quotation with a VIN, then issue it | The vehicle is reserved for three days | ☐ | BC |
| 2.3 | Sales Advisor | A second quotation for the same customer and vehicle | Refused | ☐ | BC |
| 2.4 | Two users together | Reserve the same VIN at the same moment | One reservation succeeds | ☐ | TC-RES |
| 2.5 | Administrator | Set the expiry in the past and run the expiry job | The vehicle is available again | ☐ | TC-RES-03 |
| 2.6 | Sales Advisor | A discount above the limit | Waits for the Branch Manager, and above that limit the General Manager | ☐ | DEAL |
| 2.7 | Sales Advisor, Cashier | Request a deposit, confirm the receipt | The receipt prints; the deposit is deducted from the invoice | ☐ | TC-FIN-05 |
| 2.8 | Sales Advisor, Accountant | Confirm the sale, invoice and collect | The deal is locked; the cost is booked for the VIN | ☐ | BC |
| 2.9 | Storekeeper | Inspection, handover with a wrong VIN, then the right one with both signatures | The wrong VIN is refused; the right one closes the delivery | ☐ | TC-HND-01, TC-HND-03 |
| 2.10 | Sales Advisor, Accountant | Financed sale: approval and Bank PO, then invoice | No invoice without the number; the invoice names the party of the approval | ☐ | TC-BPO-01, BC |

### 3. Pricing and test drives (approved by Sales)

| # | Role | Steps | Expected result | Pass / Fail | Automated test |
|---|---|---|---|---|---|
| 3.1 | Sales Advisor | Price list, coupon and promotion on separate quotations | The price is right each time | ☐ | BC |
| 3.2 | Sales Advisor | Two offers on one deal | The second needs the General Manager | ☐ | BC |
| 3.3 | Sales Advisor | Book a test drive, then another for the same vehicle and time | The second is refused | ☐ | CRM |
| 3.4 | Sales Advisor | Close the test drive without an outcome, then with one | The outcome is required and is in the report | ☐ | CRM |

### 4. Vehicle cancellation and return (approved by Sales and Finance)

| # | Role | Steps | Expected result | Pass / Fail | Automated test |
|---|---|---|---|---|---|
| 4.1 | Sales Advisor, Branch Manager | Cancel a deal with a deposit: reason, deposit decision, approval | The VIN is released; the refund or retention is prepared in draft | ☐ | TC-RES-05b |
| 4.2 | Accountant, Finance Manager | Request the approval of the refund, then post | The preparer cannot approve | ☐ | FC |
| 4.3 | Sales Advisor, Branch Manager | Return request for a delivered vehicle, approve, receive | No receipt without an approved request; on hold until a new inspection | ☐ | TC-RET |
| 4.4 | Accountant | Credit note linked to the original invoice | The request closes after the receipt and the credit note | ☐ | TC-RET |

### 5. Financial close (approved by Finance)

| # | Role | Steps | Expected result | Pass / Fail | Automated test |
|---|---|---|---|---|---|
| 5.1 | Administrator | Import vendors, customers, employees, vehicles, then opening balances: check, import | The check keeps nothing; one balanced draft entry per branch | ☐ | IMP, MIG |
| 5.2 | Accountant | Agree the opening entry with the trial balance, request its approval | A second person approves it | ☐ | FC |
| 5.3 | Accountant | A cost that arrives after the vehicle is sold | Moves to the cost of sales of the same VIN | ☐ | FC |
| 5.4 | Accountant | Month-end tasks, one difference left without a note | Not sent to review until it is corrected or explained | ☐ | FH |
| 5.5 | Finance Manager | Close the month, post an entry in it, reopen with a reason | The entry is refused; the reason is in the log | ☐ | FH, FC |
| 5.6 | Accountant | Business invoice, consumer invoice and credit note in the ZATCA test environment | Accepted, with a QR code | ☐ | - |

### 6. Payroll (approved by HR and Finance)

| # | Role | Steps | Expected result | Pass / Fail | Automated test |
|---|---|---|---|---|---|
| 6.1 | HR Officer | Compute payslips before the inputs are closed | Refused | ☐ | PAY-01 |
| 6.2 | HR Officer, HR Manager | Load the inputs, resolve the exceptions, close | The preparer cannot close them | ☐ | HR |
| 6.3 | HR Officer | Compute a normal salary, overtime, absence, leave, a mid-month joiner, an adjustment | Each item is on the payslip and matches the manual calculation | ☐ | PAY-01, PAY-02, PAY-03 |
| 6.4 | HR Officer, HR Manager | Leaver: clearance, approved settlement, last payslip | The approved award and unused leave are in the net | ☐ | PAY-04 |
| 6.5 | HR Manager | Review the payroll variance, validate the payslips | Whoever computed them cannot validate | ☐ | PAY-05, PAY-07 |
| 6.6 | Accountant | Payroll entry and WPS file | The entry balances; the file total equals the net of the payslips | ☐ | PAY-06 |
| 6.7 | HR and Finance | One period in parallel with the current payroll | Every difference is explained and approved | ☐ | - |

### 7. Customers and vehicles, IF-01 and IF-05 (approved by Sales and the DMS team)

| # | Steps | Expected result | Pass / Fail | Automated test |
|---|---|---|---|---|
| 7.1 | A new customer from the DMS | A new customer with both IDs | ☐ | LINK |
| 7.2 | A customer whose phone or ID exists in Odoo | Linked, not duplicated | ☐ | LINK |
| 7.3 | A vehicle whose VIN exists | Linked, not duplicated | ☐ | LINK |
| 7.4 | A customer and a vehicle of Odoo appear in the DMS | Only after the connection is open | ☐ | - |

### 8. Parts quantities, IF-02 (approved by Finance and the DMS team)

| # | Steps | Expected result | Pass / Fail | Automated test |
|---|---|---|---|---|
| 8.1 | A movement, a return and an adjustment | Quantities in Odoo equal the DMS | ☐ | LINK |
| 8.2 | Daily reconciliation | No unexplained difference | ☐ | LINK |
| 8.3 | Move a part or change its quantity in Odoo | Refused | ☐ | LINK |

### 9. Maintenance order reference, IF-03 (approved by Finance and the DMS team)

| # | Steps | Expected result | Pass / Fail | Automated test |
|---|---|---|---|---|
| 9.1 | An order, a status change, then its closure or cancellation | Read-only, with its customer, VIN and last status | ☐ | LINK |
| 9.2 | Create or change an order in Odoo | Not available | ☐ | LINK |

### 10. Parts and maintenance invoices, IF-04 and IF-06 (approved by Finance and the DMS team)

| # | Steps | Expected result | Pass / Fail | Automated test |
|---|---|---|---|---|
| 10.1 | A customer-paid invoice, sent twice | Posted once with equal totals and no stock move | ☐ | LINK |
| 10.2 | A warranty or internal order | No customer invoice | ☐ | LINK |
| 10.3 | An invoice whose total differs | Stops in the exceptions | ☐ | LINK |
| 10.4 | A credit note of the DMS | Linked to its original invoice | ☐ | LINK |
| 10.5 | Send the invoice to ZATCA in the test environment | Accepted | ☐ | - |

### 11. Access and readiness (approved by Management and IT)

| # | Steps | Expected result | Pass / Fail | Automated test |
|---|---|---|---|---|
| 11.1 | Sign in with each of the 11 job roles | Each sees what the matrix says and no more | ☐ | STD |
| 11.2 | A Sales Advisor looks for cost, margin, payroll or a colleague's customers | Not available | ☐ | STD |
| 11.3 | The Auditor changes an entry | Refused | ☐ | STD |
| 11.4 | Review the migration reconciliation, the training record and the open defects | No critical defect is open | ☐ | - |

---

| Area | Owner at Tasneem | Date | Signature |
|---|---|---|---|
| 1 to 11, one line each | | | |
