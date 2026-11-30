"""Arabic terms not yet in any ar.po (new strings), and per-module overrides.

Everything already translated in addons/*/i18n/ar.po is reused automatically by make_ar_po.py.
"""
AR = {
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
    },
}
