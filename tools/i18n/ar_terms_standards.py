"""Arabic terms of the standards, job roles, month close, payroll and opening data import."""

STANDARDS = {
    "Reopen a Closed Month":
        "إعادة فتح شهر مغلق",
    "A Saudi registered in GOSI for the first time on or after 3 July 2024: the pension contribution rises every July until 2028.":
        "سعودي سُجل في التأمينات الاجتماعية لأول مرة في 3 يوليو 2024 أو بعده: يرتفع اشتراك المعاش كل يوليو حتى 2028.",
    "New GOSI System":
        "نظام التأمينات الجديد",
    "Computed by":
        "احتسبها",
    "Payroll Variance between Months":
        "فروق الرواتب بين الشهور",
    "Payslip":
        "قسيمة الراتب",
    "Period End":
        "نهاية الفترة",
    "Gross":
        "الإجمالي",
    "Gross, Previous Month":
        "الإجمالي للشهر السابق",
    "Net":
        "الصافي",
    "Net, Previous Month":
        "الصافي للشهر السابق",
    "Net Difference":
        "فرق الصافي",
    "Change":
        "التغيير",
    "First Payslip":
        "أول قسيمة",
    "Higher":
        "أعلى",
    "Lower":
        "أقل",
    "Same":
        "بلا تغيير",
    "Validated payslips already use these inputs. Record the difference as an adjustment in the next month.":
        "استخدمت قسائم معتمدة هذه المدخلات بالفعل. سجّل الفرق كتسوية في الشهر التالي.",
    "%(employee)s is not on closed payroll inputs of %(month)s. Close the inputs first.":
        "%(employee)s غير موجود في مدخلات رواتب مغلقة لشهر %(month)s. أغلق المدخلات أولًا.",
    "%s leaves in this period: approve the final settlement first.":
        "تنتهي خدمة %s في هذه الفترة: اعتمد التسوية النهائية أولًا.",
    "The payslips are validated by a second person, not by the one who computed them.":
        "يعتمد القسائم شخص ثانٍ غير الذي احتسبها.",
    "The asset model for company-use vehicles is not set for %s. Ask the accountant to set it in Settings.":
        "لم يُحدد نموذج أصل مركبات استخدام الشركة لفرع %s. يحدده المحاسب من الإعدادات.",
    "A payslip is computed only after the payroll inputs of its month are closed.":
        "لا تُحتسب القسيمة إلا بعد إغلاق مدخلات رواتب شهرها.",
    "Payslips Need Closed Inputs":
        "القسائم تتطلب مدخلات مغلقة",
    "Whoever computed a payslip does not validate it.":
        "من احتسب القسيمة لا يعتمدها.",
    "Payslips Need a Second Person":
        "القسائم تتطلب شخصًا ثانيًا",
    "Asset model of the vehicles moved to company use. While empty, \"Move to Company Use\" is refused.":
        "نموذج أصل المركبات المحولة لاستخدام الشركة. إذا كان فارغًا يُرفض «نقل لاستخدام الشركة».",
    "payslips not validated":
        "قسائم رواتب غير معتمدة",
    "landed costs without a vendor bill":
        "تكاليف إضافية بلا فاتورة مورد",
    "depreciation entries not posted":
        "قيود إهلاك غير مرحّلة",
    "overdue customer invoices":
        "فواتير عملاء متأخرة",
    "vehicles sold without a cost or at a loss":
        "مركبات بيعت بلا تكلفة أو بخسارة",
    "e-invoices waiting or rejected":
        "فواتير إلكترونية بانتظار الإرسال أو مرفوضة",
    "draft entries":
        "قيود مسودة",
    "Landed costs without a vendor bill accrued":
        "إثبات استحقاق التكاليف الإضافية التي لم تصل فواتيرها",
    "Accruals and prepaid expenses posted":
        "ترحيل المستحقات والمصروفات المدفوعة مقدمًا",
    "Depreciation posted, company-use vehicles included":
        "ترحيل الإهلاك شاملًا مركبات استخدام الشركة",
    "Customer and supplier ageing reviewed":
        "مراجعة أعمار ديون العملاء والموردين",
    "Cost of sales and gross margin by VIN reviewed":
        "مراجعة تكلفة المبيعات ومجمل الربح لكل رقم هيكل",
    "E-invoices sent and rejected ones corrected":
        "إرسال الفواتير الإلكترونية وتصحيح المرفوض منها",
    "Draft entries of the month posted or cancelled":
        "ترحيل قيود الشهر المسودة أو إلغاؤها",
    "Trial balance, profit and loss and balance sheet reviewed":
        "مراجعة ميزان المراجعة وقائمة الدخل والمركز المالي",
    "Only the finance manager can reopen a month.":
        "لا يعيد فتح الشهر إلا المدير المالي.",
    "%s is not closed.":
        "%s غير مغلق.",
    "Reopen the Month":
        "إعادة فتح الشهر",
    "A later month is closed: reopen that one first.":
        "يوجد شهر لاحق مغلق: أعد فتحه أولًا.",
    "Month reopened by %(user)s: %(reason)s":
        "أعاد %(user)s فتح الشهر: %(reason)s",
    "The checklist is in review or closed.":
        "القائمة قيد المراجعة أو مغلقة.",
    "%s is not open.":
        "%s ليس مفتوحًا.",
    "Send the checklist to review first.":
        "أرسل القائمة للمراجعة أولًا.",
    "The month is closed by a second person, not by the one who prepared it.":
        "يغلق الشهر شخص ثانٍ غير الذي أعده.",
    "%(task)s: %(count)s %(label)s. Correct them, or explain them in the note.":
        "%(task)s: %(count)s %(label)s. صححها أو اشرحها في الملاحظة.",
    "Month-end close":
        "إقفال نهاية الشهر",
    "The lock date goes back to the end of the month before. The reason is kept in the period lock log.":
        "يعود تاريخ القفل إلى نهاية الشهر السابق، ويُحفظ السبب في سجل قفل الفترات.",
    "Changed":
        "المتغيرة",
    "The asset model for vehicles moved to company use: straight line over five years by default.":
        "نموذج أصل المركبات المحولة لاستخدام الشركة: قسط ثابت على خمس سنوات افتراضيًا.",
    "Send to Review":
        "إرسال للمراجعة",
    "Back to Tasks":
        "العودة إلى المهام",
    "A second person reviews the checklist and closes the month.":
        "يراجع شخص ثانٍ القائمة ثم يغلق الشهر.",
    "Payroll Variance":
        "فروق الرواتب",
    "Approved Overtime":
        "عمل إضافي معتمد",
    "Adjustment of an Earlier Month":
        "تسوية شهر سابق",
    "Unused Annual Leave":
        "رصيد الإجازة السنوية غير المستخدم",
    "Other Settlement Items":
        "بنود تسوية أخرى",
    "Absence and Lateness":
        "الغياب والتأخير",
    "%s imported.":
        "تم استيراد %s.",
    "Check: %(ok)s right, %(bad)s to correct. Nothing was imported.":
        "نتيجة الفحص: %(ok)s سليم و%(bad)s يحتاج تصحيحًا. لم يُستورد شيء.",
    "Create all these records?":
        "هل تريد إنشاء كل هذه السجلات؟",
    "Customers":
        "العملاء",
    "Filename":
        "اسم الملف",
    "Import Opening Data":
        "استيراد البيانات الافتتاحية",
    "Import Opening Data Row":
        "صف استيراد البيانات الافتتاحية",
    "Only an administrator imports the opening data.":
        "لا يستورد البيانات الافتتاحية إلا مدير النظام.",
    "Opening Balances":
        "الأرصدة الافتتاحية",
    "Opening Date":
        "تاريخ الافتتاح",
    "Opening balance":
        "رصيد افتتاحي",
    "Opening balances %s":
        "الأرصدة الافتتاحية %s",
    "To Correct":
        "تحتاج تصحيحًا",
    "Vendors and Finance Companies":
        "الموردون وجهات التمويل",
    "What to Import":
        "البيانات المطلوب استيرادها",
    "a receivable or payable needs its partner":
        "حساب الذمم يحتاج اسم الشريك",
    "an employee with this ID number exists":
        "يوجد موظف بنفس رقم الهوية",
    "debit and credit differ by %s":
        "المدين والدائن مختلفان بمقدار %s",
    "empty: %s":
        "حقل فارغ: %s",
    "partner_type is vendor or finance_bank":
        "قيمة partner_type هي vendor أو finance_bank",
    "the vehicle stock comes from Import Opening VINs, not from this file":
        "مخزون المركبات يأتي من استيراد أرصدة المركبات الافتتاحية وليس من هذا الملف",
    "unknown account \"%s\"":
        "حساب غير معروف \"%s\"",
    "unknown branch \"%s\"":
        "فرع غير معروف \"%s\"",
    "unknown department \"%s\"":
        "قسم غير معروف \"%s\"",
    "unknown language \"%s\"":
        "لغة غير معروفة \"%s\"",
    "unknown manager \"%s\": write the manager first":
        "مدير غير معروف \"%s\": اكتب المدير أولًا",
    "unknown partner \"%s\": import the partners first":
        "شريك غير معروف \"%s\": استورد الشركاء أولًا",
    "write a debit or a credit":
        "اكتب مبلغًا مدينًا أو دائنًا",
    "Inter-Branch (outside the scope of VAT)":
        "بين الفروع (خارج نطاق ضريبة القيمة المضافة)",
    "Transfer at cost between branches of the same taxable person (one VAT registration): not a supply for VAT.":
        "نقل بالتكلفة بين فروع الشخص الخاضع للضريبة نفسه (تسجيل ضريبي واحد): لا يُعد توريدًا خاضعًا للضريبة.",
    "%(type)s is %(days)s calendar days at most.":
        "الحد الأقصى لـ %(type)s هو %(days)s يومًا تقويميًا.",
    "All deals of the branch; approves discounts within the manager limit, cancellations, returns and deposit decisions.":
        "كل صفقات الفرع؛ يعتمد الخصومات ضمن حد المدير والإلغاءات والمرتجعات وقرارات العربون.",
    "Approves above every limit: discounts, purchase orders and payments. Reads the books.":
        "يعتمد ما فوق كل حد: الخصومات وأوامر الشراء والمدفوعات. يطّلع على الدفاتر.",
    "Approves payments, credit notes and entries; locks, closes and reopens periods.":
        "يعتمد المدفوعات والإشعارات الدائنة والقيود، ويقفل الفترات ويغلقها ويعيد فتحها.",
    "Approves vacancies, closes the payroll inputs and approves settlements.":
        "يعتمد الشواغر ويغلق مدخلات الرواتب ويعتمد التسويات.",
    "Auditor":
        "مراجع حسابات",
    "Bereavement Leave (brother or sister)":
        "إجازة وفاة (أخ أو أخت)",
    "Bereavement Leave (spouse, parents, children)":
        "إجازة وفاة (الزوج والوالدان والأبناء)",
    "Cashier":
        "أمين صندوق",
    "Confirms the deposits received.":
        "يؤكد العرابين المستلمة.",
    "Employee files, attendance, leave, recruitment and payroll inputs.":
        "ملفات الموظفين والحضور والإجازات والتوظيف ومدخلات الرواتب.",
    "Finance Manager":
        "المدير المالي",
    "HR Manager":
        "مدير الموارد البشرية",
    "HR: Saudi public holidays of the next year":
        "الموارد البشرية: العطلات الرسمية السعودية للسنة القادمة",
    "Job Role":
        "الدور الوظيفي",
    "Longest Leave (calendar days)":
        "أقصى مدة للإجازة (أيام تقويمية)",
    "Own leads, quotations, deposits requests, test drives. No cost and no margin.":
        "فرصه وعروض أسعاره وطلبات العربون وتجارب القيادة فقط. بلا تكلفة ولا هامش.",
    "Prepares invoices, bills, payments and entries. Does not approve payments.":
        "يُعد الفواتير والمدفوعات والقيود، ولا يعتمد المدفوعات.",
    "Purchasing Officer":
        "مسؤول المشتريات",
    "Reads the accounting, changes nothing.":
        "يطّلع على المحاسبة ولا يغيّر شيئًا.",
    "Receives, inspects, transfers and delivers vehicles.":
        "يستلم المركبات ويفحصها وينقلها ويسلمها.",
    "Requests for quotation, orders and shipments; orders above the limit wait for approval.":
        "طلبات عروض الأسعار وأوامر الشراء والشحنات؛ وما فوق الحد ينتظر الاعتماد.",
    "Sales Advisor":
        "مستشار مبيعات",
    "Storekeeper":
        "أمين مستودع",
    "The days the Saudi labour law or the company allows for one leave. 0 = no limit.":
        "الأيام التي يسمح بها نظام العمل السعودي أو الشركة للإجازة الواحدة. 0 = بلا حد.",
    "Time Off":
        "الإجازات",
    "Time Off Type":
        "نوع الإجازة",
    "The vehicle is sold to the other branch at its current cost (outside the scope of VAT: one\n                    taxable person) and stays in transit until the receiving branch validates its receipt.":
        "تُباع المركبة للفرع الآخر بتكلفتها الحالية (خارج نطاق ضريبة القيمة المضافة: شخص خاضع واحد) وتبقى قيد النقل حتى يصادق الفرع المستلم على استلامها.",
    "Order of the files: vendors, customers, employees, vehicles (Import Opening VINs), then the opening\n                    balances. The check tries every row and keeps nothing.":
        "ترتيب الملفات: الموردون ثم العملاء ثم الموظفون ثم المركبات (استيراد أرصدة المركبات الافتتاحية) ثم الأرصدة الافتتاحية. الفحص يجرب كل صف ولا يحفظ شيئًا.",
    "Location of Returned Vehicles":
        "موقع المركبات المرتجعة",
    "A vehicle returned by its customer is received here and stays on hold until a new inspection passes. Empty = the main stock location.":
        "تُستلم هنا المركبة التي يرجعها العميل وتبقى موقوفة حتى ينجح فحص جديد. فارغ = موقع المخزون الرئيسي.",
    "Available for sale":
        "متاح للبيع",
    "Available for sale by model":
        "المتاح للبيع حسب الموديل",
    "Demo car":
        "سيارة تجربة",
    "Open payments not included":
        "لا يشمل المدفوعات غير المطابقة",
}
