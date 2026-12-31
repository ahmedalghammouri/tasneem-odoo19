"""Arabic terms not yet in any ar.po (new strings), and per-module overrides.

Everything already translated in addons/*/i18n/ar.po is reused automatically by make_ar_po.py.
"""
AR = {
    "The order invoice was reversed by credit note %(note)s.": "عُكست فاتورة الطلب بالإشعار الدائن %(note)s.",
    "Vehicle Management": "إدارة السيارات",
    "All Vehicles": "كل السيارات",
    "Deposits are registered on the quotation with \"Register Deposit\".": "تُسجَّل العرابين من عرض السعر بزر «تسجيل عربون».",
    "Posted": "مُرحّلة",
    "With a decision": "عليها قرار",
    "I360 Vm Currency": "العملة",
    "Bank Deals": "صفقات البنوك",
    "Vehicle Analysis": "تحليل السيارات",
    "Brands and Chery DMS": "العلامات التجارية ونظام شيري DMS",
    "Customer Return": "إرجاع من العميل",
    "Opening Stock": "رصيد افتتاحي",
    "Returned by the customer: a new inspection must pass before resale.": "أعادها العميل: يجب اجتياز فحص جديد قبل إعادة البيع.",
    "Put on hold without a stated reason.": "تم الإيقاف دون ذكر سبب.",
    "Put on hold from the Inventory vehicle form.": "تم الإيقاف من نموذج السيارة في المخزون.",
    "Imported On Hold with the opening stock (file %s).": "استُوردت موقوفة مع الرصيد الافتتاحي (الملف %s).",
    "Financed sales by bank, with the Bank PO. Select records and use Print, Bank Deals for the printed report.":
        "المبيعات الممولة حسب البنك مع رقم أمر شراء البنك. حدد السجلات واستخدم طباعة، صفقات البنوك للتقرير المطبوع.",
}

# In the Vehicle Management app the vehicles are «السيارات» (the app is «إدارة السيارات»);
# elsewhere the existing label «المركبات» stays.
OVERRIDES = {
    'industry360_vehicle_management': {
        "Vehicles": "السيارات",
        "Vehicle Management": "إدارة السيارات",
        "Release": "إفراج",
        "Received": "مستلم",
        "Draft": "مسودة",
        "Cancelled": "ملغى",
        "Applied": "مطبّق",
        "Open": "مفتوح",
        "Transferred": "محوّل",
        "Refunded": "مُسترد",
        "Retained": "محتفظ به",
    },
}

AR.update({
    "%(decision)s of %(amount)s approved by %(user)s: %(reason)s. Draft accounting document(s) were prepared for the accountant to post.": "اعتُمد %(decision)s بمبلغ %(amount)s بواسطة %(user)s: %(reason)s. جُهّزت مستندات محاسبية مسودة ليرحّلها المحاسب.",
    "%(why)s Decide for deposit %(deposit)s (%(amount)s): extend the reservation, transfer, refund or retain.": "%(why)s قرّر بشأن العربون %(deposit)s (%(amount)s): تمديد الحجز أو التحويل أو الاسترداد أو الاحتفاظ.",
    "'Daily Cash Receipts'": "'Daily Cash Receipts'",
    "'Deposit Receipt - %s' % object.name": "'Deposit Receipt - %s' % object.name",
    '<span class="o_stat_text">Deposits</span>': '<span class="o_stat_text">العرابين</span>',
    '<span class="o_stat_text">Open Deposits</span>': '<span class="o_stat_text">عرابين مفتوحة</span>',
    "<strong>Balance due</strong>": "<strong>المبلغ المتبقي</strong>",
    "<strong>Terms:</strong> PLACEHOLDER - Deposit terms to be provided by Tasneem.": "<strong>الشروط:</strong> مؤقت - شروط العربون ستقدمها تسنيم.",
    "<strong>Total</strong>": "<strong>الإجمالي</strong>",
    "A decision is needed for this deposit: keep it for the order, transfer it, refund it or retain it.": "يلزم قرار لهذا العربون: إبقاؤه للطلب أو تحويله أو استرداده أو الاحتفاظ به.",
    "A deposit can only move to an order of the same branch.": "لا يُحوَّل العربون إلا إلى طلب في نفس الفرع.",
    "A deposit can only move to an order of the same customer.": "لا يُحوَّل العربون إلا إلى طلب لنفس العميل.",
    "A deposit is always created as a draft.": "يُنشأ العربون دائمًا كمسودة.",
    'A received deposit cannot be moved to another order, vehicle, customer or amount. Use "Transfer Deposit" (approved by a Vehicle Manager).': "لا يمكن نقل عربون مستلم إلى طلب أو سيارة أو عميل آخر أو تغيير مبلغه. استخدم «تحويل العربون» (باعتماد مدير السيارات).",
    "A received deposit of at least %(minimum)s is required before reserving a vehicle (received: %(received)s).": "يلزم عربون مستلم لا يقل عن %(minimum)s قبل حجز السيارة (المستلم: %(received)s).",
    "Accounting": "المعالجة المحاسبية",
    "Advance payment (no VAT)": "دفعة مقدمة (بدون ضريبة)",
    "Amount": "المبلغ",
    "Amount in words": "المبلغ كتابة",
    "Application": "التطبيق",
    "Applied": "مطبّق",
    "Approved by": "اعتمده",
    "Approved on": "تاريخ الاعتماد",
    "Approved. The accountant posts the draft document(s) below; the deposit then closes.": "تم الاعتماد. يرحّل المحاسب المستندات المسودة أدناه، ثم يُقفل العربون.",
    "Bank Transfer": "تحويل بنكي",
    "Card / mada": "بطاقة / مدى",
    "Card slip, transfer or cheque number.": "رقم إيصال البطاقة أو الحوالة أو الشيك.",
    "Cash": "نقدًا",
    "Cheque": "شيك",
    "Choose another order that is not cancelled.": "اختر طلبًا آخر غير ملغى.",
    "Confirm Receipt": "تأكيد الاستلام",
    "Confirms the receipt of vehicle deposits (posts the payment).": "يؤكد استلام عرابين السيارات (يرحّل الدفعة).",
    "Customer ID": "هوية العميل",
    "Daily Cash Receipts": "المقبوضات اليومية",
    "Decision": "القرار",
    "Decision Amount": "مبلغ القرار",
    "Decision Needed": "يلزم قرار",
    "Decision Reason": "سبب القرار",
    "Decision approved.": "تم اعتماد القرار.",
    "Deposit": "العربون",
    "Deposit %(deposit)s %(order)s": "عربون %(deposit)s %(order)s",
    "Deposit %(deposit)s exceeds the invoice: %(amount)s remain open. Refund the excess or apply it.": "العربون %(deposit)s أكبر من الفاتورة: يتبقى %(amount)s مفتوحًا. أعد الزيادة أو طبّقها.",
    "Deposit %(deposit)s: journal %(journal)s belongs to another branch. Use a cash or bank journal of %(company)s.": "العربون %(deposit)s: اليومية %(journal)s تخص فرعًا آخر. استخدم يومية صندوق أو بنك لـ %(company)s.",
    "Deposit %(deposit)s: the branch must be the branch of order %(order)s (%(company)s).": "العربون %(deposit)s: يجب أن يكون الفرع هو فرع الطلب %(order)s (%(company)s).",
    "Deposit %(old)s (%(amount)s) transferred from %(source)s to %(target)s by %(user)s: %(reason)s": "حُوّل العربون %(old)s (%(amount)s) من %(source)s إلى %(target)s بواسطة %(user)s: %(reason)s",
    "Deposit %s has no open amount to decide on.": "لا يوجد مبلغ مفتوح في العربون %s لاتخاذ قرار بشأنه.",
    "Deposit %s is already received.": "العربون %s مستلم بالفعل.",
    "Deposit Accounting": "المعالجة المحاسبية للعربون",
    "Deposit Decision (Refund or Retain)": "قرار العربون (استرداد أو احتفاظ)",
    "Deposit Receipt": "سند قبض عربون",
    "Deposit Required to Reserve": "اشتراط العربون للحجز",
    "Deposit decision needed": "يلزم قرار بشأن العربون",
    "Deposit excess: refund or apply": "زيادة في العربون: استرداد أو تطبيق",
    "Deposit received": "عربون مستلم",
    "Less: deposit received": "يُخصم: عربون مستلم",
    "Deposit received by %(user)s (%(mode)s).": "استلم العربون %(user)s (%(mode)s).",
    "Deposit refund %(deposit)s: %(reason)s": "استرداد العربون %(deposit)s: %(reason)s",
    "Deposit transfer %s": "تحويل العربون %s",
    "Deposits of this order exceed the invoice:": "عرابين هذا الطلب أكبر من الفاتورة:",
    "Deposits received per branch and journal. Select them and use Print, Daily Cash Receipts.": "العرابين المستلمة حسب الفرع واليومية. حددها واستخدم طباعة، المقبوضات اليومية.",
    "Down-payment Invoice": "فاتورة الدفعة المقدمة",
    "Down-payment tax invoice": "فاتورة ضريبية للدفعة المقدمة",
    "Draft documents are prepared for the accountant: a refund payment (and a credit note\n                    for a down-payment invoice), or a retention entry to the retained deposits account. Tax treatment\n                    of retention is pending the accountant's decision (FR-06).": "تُجهَّز مستندات مسودة للمحاسب: دفعة استرداد (وإشعار دائن لفاتورة الدفعة المقدمة)، أو قيد احتفاظ إلى حساب العرابين المحتفظ بها. المعالجة الضريبية للاحتفاظ بانتظار قرار المحاسب (FR-06).",
    "Give the reason for the decision.": "اكتب سبب القرار.",
    "Give the reason for the transfer.": "اكتب سبب التحويل.",
    "I360 Vm Deposit Count": "عدد العرابين",
    "Income account for retained deposits. Pending the accountant's decision (FR-06).": "حساب إيراد العرابين المحتفظ بها. بانتظار قرار المحاسب (FR-06).",
    "Journal Entries": "القيود المحاسبية",
    "Keep for the Order": "إبقاء للطلب",
    "Kept for the order by %s.": "أُبقي للطلب بواسطة %s.",
    "Method": "الطريقة",
    "Migrated from payment %s (before v0.6.0).": "نُقل من الدفعة %s (قبل v0.6.0).",
    "Minimum Deposit": "الحد الأدنى للعربون",
    "Needs Decision": "يلزم قرار",
    "New Order": "الطلب الجديد",
    "No deposits yet": "لا توجد عرابين بعد",
    "Number": "الرقم",
    "Older than 30 days": "أقدم من 30 يومًا",
    "Only a Vehicle Cashier or an accountant can confirm the receipt of a deposit.": "تأكيد استلام العربون لأمين صندوق السيارات أو المحاسب فقط.",
    "Only a Vehicle Manager can approve this.": "الاعتماد لمدير السيارات فقط.",
    "Only a draft deposit can be cancelled.": "لا يُلغى إلا العربون المسودة.",
    "Only a received deposit that is not yet applied to an invoice can be transferred.": "لا يُحوَّل إلا العربون المستلم غير المطبّق على فاتورة.",
    "Only draft or cancelled deposits can be deleted.": "لا يُحذف إلا العربون المسودة أو الملغى.",
    "Open": "مفتوح",
    "Open Deposits": "عرابين مفتوحة",
    "Open Deposits after this Invoice": "عرابين مفتوحة بعد هذه الفاتورة",
    "Open:": "مفتوح:",
    "Order": "الطلب",
    "Order %s is cancelled.": "الطلب %s ملغى.",
    "Order %s is cancelled: refund, retain or transfer the deposit.": "الطلب %s ملغى: استرد العربون أو احتفظ به أو حوّله.",
    "Partially Applied": "مطبّق جزئيًا",
    "Payment": "الدفعة",
    "Payment Method": "طريقة الدفع",
    "Payment method": "طريقة الدفع",
    "Pending the accountant's decision (FR-06).": "بانتظار قرار المحاسب (FR-06).",
    "Pending the accountant's decision (FR-06). Advance payment: customer payment, no VAT. Down-payment tax invoice: Odoo's standard down-payment invoice with the order's taxes.": "بانتظار قرار المحاسب (FR-06). دفعة مقدمة: دفعة عميل بدون ضريبة. فاتورة ضريبية للدفعة المقدمة: فاتورة الدفعة المقدمة القياسية في أودو بضرائب الطلب.",
    "Print Receipt": "طباعة السند",
    "Received by": "استلمه",
    "Refund Approved": "استرداد معتمد",
    "Refund Credit Note": "إشعار دائن للاسترداد",
    "Refund Payment": "دفعة الاسترداد",
    "Refund of Deposit": "استرداد العربون",
    "Refund of deposit %s": "استرداد العربون %s",
    "Refund or Retain": "استرداد أو احتفاظ",
    "Refunded": "مُسترد",
    "Register a deposit from the quotation; the cashier confirms the receipt.": "سجّل العربون من عرض السعر، ويؤكد أمين الصندوق الاستلام.",
    "Reservation %(res)s expires on %(date)s and has deposit %(deposit)s: extend it, or decide on the deposit.": "الحجز %(res)s ينتهي في %(date)s وعليه العربون %(deposit)s: مدّده أو قرّر بشأن العربون.",
    "Reservation Valid Until": "الحجز ساري حتى",
    "Reservation with deposit expires soon": "حجز عليه عربون ينتهي قريبًا",
    "Reserve VIN is refused until the order has a received deposit of at least the minimum.": "يُرفض حجز رقم الهيكل حتى يكون على الطلب عربون مستلم لا يقل عن الحد الأدنى.",
    "Retain Approved": "احتفاظ معتمد",
    "Retained": "محتفظ به",
    "Retained Deposit": "عربون محتفظ به",
    "Retained Deposits Account": "حساب العرابين المحتفظ بها",
    "Retained deposit %(deposit)s: %(reason)s": "عربون محتفظ به %(deposit)s: %(reason)s",
    "Retention Entry": "قيد الاحتفاظ",
    "Sales order": "أمر البيع",
    'Set the "Retained Deposits Account" in Vehicle Management settings for %s before retaining a deposit (pending the accountant\'s decision, FR-06).': "حدّد «حساب العرابين المحتفظ بها» في إعدادات إدارة السيارات لـ %s قبل الاحتفاظ بعربون (بانتظار قرار المحاسب، FR-06).",
    "Tax invoice": "الفاتورة الضريبية",
    "The amount must be between 0 and the open amount %s.": "يجب أن يكون المبلغ بين 0 والمبلغ المفتوح %s.",
    "The deposit amount must be positive.": "يجب أن يكون مبلغ العربون موجبًا.",
    "The order invoice was reversed by credit note %s.": "عُكست فاتورة الطلب بالإشعار الدائن %s.",
    "The order was cancelled before v0.6.0.": "أُلغي الطلب قبل v0.6.0.",
    "The order was cancelled.": "أُلغي الطلب.",
    "The reservation expired and the vehicle is available again.": "انتهى الحجز وعادت السيارة متاحة.",
    "The status of a deposit changes only through its buttons.": "تتغير حالة العربون من أزراره فقط.",
    "This deposit is an advance on the vehicle price; it is deducted from the final invoice.": "هذا العربون دفعة مقدمة من سعر السيارة، ويُخصم من الفاتورة النهائية.",
    'This payment belongs to a received deposit: use "Transfer Deposit".': "هذه الدفعة تخص عربونًا مستلمًا: استخدم «تحويل العربون».",
    "Today": "اليوم",
    "Transfer Deposit": "تحويل العربون",
    "Transfer a Deposit to Another Order": "تحويل عربون إلى طلب آخر",
    "Transferred": "محوّل",
    "Transferred from": "محوّل من",
    "Transferred to": "محوّل إلى",
    "Vehicle Cashier": "أمين صندوق السيارات",
    "Vehicle Deposit": "عربون السيارة",
    "Vehicle Deposits": "عرابين السيارات",
    "Vehicle reserved until": "السيارة محجوزة حتى",
    "remain open. Refund the excess or apply it.": "يتبقى مفتوحًا. أعد الزيادة أو طبّقها.",
})

# Vehicle wording: «السيارة / السيارات», never «المركبة / المركبات» (applied to every Arabic term).
REPLACE = [('مركبات', 'سيارات'), ('مركبة', 'سيارة'), ('المركبه', 'السيارة')]

# Vehicle Management Phase 2 (industry360_vehicle_deals).
from ar_terms_deals import DEALS, DEALS_OVERRIDES  # noqa: E402
AR.update({k: v for k, v in DEALS.items() if k not in AR})
OVERRIDES['industry360_vehicle_deals'] = DEALS_OVERRIDES

# Vehicle Management Phase 3 (industry360_vehicle_crm).
from ar_terms_crm import CRM, CRM_OVERRIDES  # noqa: E402
AR.update({k: v for k, v in CRM.items() if k not in AR})
OVERRIDES['industry360_vehicle_crm'] = CRM_OVERRIDES

# Phase 4 (industry360_finance_hr).
from ar_terms_fin import FIN, FIN_OVERRIDES  # noqa: E402
AR.update({k: v for k, v in FIN.items() if k not in AR})
OVERRIDES['industry360_finance_hr'] = FIN_OVERRIDES

# Blueprint controls (v0.10.0).
from ar_terms_controls import CONTROLS  # noqa: E402
AR.update({k: v for k, v in CONTROLS.items() if k not in AR})

# DMS link (v0.10.0).
from ar_terms_dms import DMS  # noqa: E402
AR.update({k: v for k, v in DMS.items() if k not in AR})
from ar_terms_dashboards import DASHBOARDS  # noqa: E402
AR.update({k: v for k, v in DASHBOARDS.items() if k not in AR})
from ar_terms_hr_finance import HR_FINANCE  # noqa: E402
AR.update({k: v for k, v in HR_FINANCE.items() if k not in AR})
from ar_terms_standards import STANDARDS  # noqa: E402
AR.update({k: v for k, v in STANDARDS.items() if k not in AR})

# The same English word has another meaning in these modules.
OVERRIDES['industry360_hr_controls'] = {"Settlement": "التسوية"}
OVERRIDES['industry360_tasneem_migration'] = {"Check": "فحص"}
OVERRIDES['industry360_automotive'] = {**OVERRIDES.get('industry360_automotive', {}), "Pass": "اجتاز", "Fail": "لم يجتز"}
